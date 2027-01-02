import argparse
import contextlib
import difflib
import io
import json
import os
import subprocess
import sys
import time
from pathlib import Path
import re

import synlynk.maintainer_hints  # noqa: F401 -- registers the fence-hint contributor on import

_SYNLYNK_DIR = ".synlynk"


def _should_skip_reconciliation() -> bool:
    """Return whether this read-only child must avoid flat-file lock writes."""
    return os.environ.get("SYNLYNK_SKIP_RECONCILE") == "1"


def _synlynk_repo_root(start=None):
    """Return the enclosing synlynk checkout, if ``start`` is inside one."""
    path = Path.cwd() if start is None else Path(start)
    if not path.is_dir():
        path = path.parent
    for candidate in (path, *path.parents):
        pyproject = candidate / "pyproject.toml"
        version_file = candidate / "VERSION"
        if not (pyproject.is_file() and version_file.is_file()):
            continue
        try:
            project_metadata = pyproject.read_text(encoding="utf-8")
        except OSError:
            continue
        if re.search(r"(?m)^\s*name\s*=\s*[\"']synlynk[\"']\s*$", project_metadata):
            return candidate
    return None


def _warn_stale_repo_version(installed_version, cwd=None):
    """Warn when an installed CLI predates the checkout it is being used in."""
    repo_root = _synlynk_repo_root(cwd)
    if repo_root is None:
        return

    try:
        repo_version = (repo_root / "VERSION").read_text(encoding="utf-8").strip()
        installed_parts = tuple(int(part) for part in str(installed_version).split("."))
        repo_parts = tuple(int(part) for part in repo_version.split("."))
    except (OSError, ValueError):
        return

    if installed_parts >= repo_parts:
        return

    print(
        "warning: installed synlynk "
        f"{installed_version} is behind this repository's VERSION {repo_version}. "
        "Your pipx-installed CLI may be stale; refresh it with "
        "`pipx install --force git+https://github.com/nikhilsoman/synlynk.git`.",
        file=sys.stderr,
    )

def _collect_brownfield_evidence(repo_path: str) -> dict:
    """Walk ``repo_path`` into the list-shaped evidence dict expected by
    ``synlynk.goal_synthesizer.synthesize_brownfield_goals``."""
    from synlynk.repo_classifier import _CODE_EXTENSIONS, _EXCLUDED_DIRS, _KNOWN_MANIFESTS

    code_files, test_files, manifests, languages = [], [], [], []
    for root, dirs, files in os.walk(repo_path):
        dirs[:] = [d for d in dirs if d not in _EXCLUDED_DIRS]
        for f in files:
            rel = os.path.relpath(os.path.join(root, f), repo_path)
            if f in _KNOWN_MANIFESTS and f not in manifests:
                manifests.append(f)
            ext = os.path.splitext(f)[1].lower()
            if ext not in _CODE_EXTENSIONS:
                continue
            if "test" in f.lower() or "spec" in f.lower():
                test_files.append(rel)
            else:
                code_files.append(rel)
            if ext not in languages:
                languages.append(ext)

    return {
        "code_files": code_files,
        "test_files": test_files,
        "manifests": manifests,
        "languages": languages,
        "open_issues": [],
        "uncommitted_diffs": [],
    }


def _synthesize_goals_for_repo(repo_path: str, non_interactive: bool, blueprint=None, charters=None):
    """Shared Welcome Fork + goal synthesis flow used by both
    ``synlynk brainstorm`` and ``synlynk brief``. Returns (mode, goals, classification)."""
    from synlynk.repo_classifier import classify_repository, RepoType, prompt_welcome_fork
    from synlynk.greenfield_blueprints import synthesize_greenfield_goals
    from synlynk.goal_synthesizer import synthesize_brownfield_goals, enrich_goals_ambient

    classification = classify_repository(repo_path)

    if blueprint:
        fork = "spin_greenfield"
    else:
        fork = prompt_welcome_fork(classification, interactive=not non_interactive)

    if fork == "spin_greenfield":
        blueprint_id = blueprint or "personal_assistant"
        selected_charters = [c.strip() for c in (charters or "").split(",") if c.strip()] or None
        goals = synthesize_greenfield_goals(blueprint_id, selected_charters)
        return "Greenfield", goals, classification

    evidence = _collect_brownfield_evidence(repo_path)
    goals = synthesize_brownfield_goals(evidence)
    goals = enrich_goals_ambient(goals, evidence)
    return "Brownfield", goals, classification


def cmd_brainstorm(args) -> None:
    """Classify the repo (Welcome Fork), synthesize strategic goals, and
    offer them for review/approval."""
    from synlynk.brief import review_and_approve_goals_tui

    repo_path = getattr(args, "path", None) or "."
    non_interactive = getattr(args, "non_interactive", False)
    mode, goals, _classification = _synthesize_goals_for_repo(
        repo_path, non_interactive, getattr(args, "blueprint", None), getattr(args, "charters", None))

    approved = review_and_approve_goals_tui(goals, interactive=not non_interactive)

    print(f"\n✦ {mode} goal synthesis complete — {len(approved)} goal(s) approved.")
    for g in approved:
        print(f"  [{g.get('priority')}] {g.get('id')}: {g.get('title')}")
    print("\nRun `synlynk brief` to generate an Executive Project Brief from these signals.")


def cmd_brief(args) -> None:
    """Generate and save an Executive Project Brief summarizing discovered
    signals and synthesized strategic goals."""
    from synlynk.brief import generate_executive_brief, save_executive_brief

    repo_path = getattr(args, "path", None) or "."
    mode, goals, classification = _synthesize_goals_for_repo(
        repo_path, non_interactive=True, blueprint=getattr(args, "blueprint", None),
        charters=getattr(args, "charters", None))

    evidence = {
        "code_files": classification.code_file_count,
        "manifests": classification.manifests,
        "test_files": classification.test_file_count,
    }
    content = generate_executive_brief(repo_path, goals, evidence, mode=mode)
    brief_path = save_executive_brief(repo_path, content)
    print(f"\n✦ Executive Project Brief saved to {brief_path}")


def cmd_probe_deps(harness=None) -> int:
    """Render dependency and harness binding checks, returning a process code."""
    from synlynk.probe_binding import probe_binding

    result = probe_binding(harness)
    rows = []
    for name, probe in result["dependencies"].items():
        rows.append((name, probe.get("installed", False), probe.get("version"), "n/a", probe.get("install_hint") or "—"))
    for name, probe in result["harnesses"].items():
        rows.append((name, probe.get("installed", False), probe.get("version"), "verified" if probe.get("auth_verified") else "unverified", probe.get("install_hint") or f"Install {name} CLI"))

    headers = ("dependency/harness", "installed", "version", "auth status", "install hint")
    rendered = []
    widths = [len(value) for value in headers]
    for row in rows:
        values = (row[0], "yes" if row[1] else "no", row[2] or "—", row[3], row[4])
        rendered.append(values)
        widths = [max(width, len(value)) for width, value in zip(widths, values)]

    def format_row(values):
        return "  " + " | ".join(value.ljust(width) for value, width in zip(values, widths))

    print(format_row(headers))
    print("  " + "-+-".join("-" * width for width in widths))
    for row in rendered:
        print(format_row(row))

    healthy = all(
        probe.get("installed") and probe.get("version")
        for probe in result["dependencies"].values()
    ) and all(
        probe.get("installed") and probe.get("version") and probe.get("auth_verified")
        for probe in result["harnesses"].values()
    )
    return 0 if healthy else 1


def cmd_watch(args) -> None:
    """Terminal HUD for live workspace state."""
    import select
    import termios
    import time
    import tty

    from synlynk import _resolve_db_path
    from synlynk.hud import CYCLES, FrameBuffer, HUDRenderer, HarnessSnapshot, JobSnapshot, _get_terminal_size, render_observatory_panel
    from synlynk.observatory import build_job_observatory_snapshot

    jobs_file = os.path.join(_SYNLYNK_DIR, "jobs.json")
    if not os.path.exists(jobs_file):
        print(f"\033[38;5;196m✗ {jobs_file} not found -- run synlynk scan first\033[0m", file=sys.stderr)
        raise SystemExit(1)

    live_mode = getattr(args, "live", False)
    refresh_seconds = 3 if live_mode else 10
    snapshot = JobSnapshot(jobs_file)
    harness_snapshot = HarnessSnapshot(_resolve_db_path())
    selected_cycle_idx = CYCLES.index("execute")
    platform_expanded = False
    show_all = False
    last_refresh = 0.0
    interactive = sys.stdin.isatty()
    fd = None
    old_settings = None

    try:
        if interactive:
            fd = sys.stdin.fileno()
            old_settings = termios.tcgetattr(fd)
            tty.setcbreak(fd)

        sys.stdout.write("\033[?1049h")
        sys.stdout.write("\033[2J")
        sys.stdout.write("\033[?25l")
        sys.stdout.flush()

        rows, cols = _get_terminal_size()
        buf = FrameBuffer(rows, cols)
        renderer = HUDRenderer(buf)
        rendered_once = False

        while True:
            now = time.time()
            need_refresh = not rendered_once or (now - last_refresh) >= refresh_seconds

            if need_refresh:
                try:
                    from synlynk.watch import check_and_refresh_ast_on_drift
                    check_and_refresh_ast_on_drift(repo_root=os.getcwd())
                except Exception:
                    pass

                rows, cols = _get_terminal_size()
                buf.rows = rows
                buf.cols = cols
                buf.clear()

                if cols < 60:
                    renderer.render_narrow_warning(cols)
                elif live_mode:
                    observatory = build_job_observatory_snapshot()
                    summary = snapshot.cycle_summary()
                    harness_data = harness_snapshot.load()
                    row = 0
                    row += renderer.render_header(summary, platform_expanded, row, harness_data=harness_data)
                    row += render_observatory_panel(buf, observatory["jobs"], observatory["rollups"], cols, start_row=row)
                    if rows - 2 > row:
                        buf.set_line(rows - 2, "  q to quit  ·  r to refresh")
                else:
                    selected_cycle = CYCLES[selected_cycle_idx]
                    summary = snapshot.cycle_summary()
                    harness_data = harness_snapshot.load()
                    row = 0
                    row += renderer.render_header(summary, platform_expanded, row, harness_data=harness_data)
                    renderer.render_sidebar(summary, selected_cycle, row, 0)
                    renderer.render_right_panel(
                        selected_cycle,
                        snapshot.active_jobs(cycle=selected_cycle),
                        snapshot.recent_jobs(n=5, cycle=selected_cycle),
                        20,
                        row,
                    )

                sys.stdout.write(buf.flush())
                sys.stdout.flush()
                rendered_once = True
                last_refresh = now

            if not interactive:
                ready, _, _ = select.select([sys.stdin], [], [], 0)
                if ready:
                    ch = sys.stdin.read(1)
                    if ch in ("q", "Q", ""):
                        break
                    if ch == "r":
                        last_refresh = 0.0
                        continue
                break

            ready, _, _ = select.select([sys.stdin], [], [], 0.1)
            if not ready:
                continue
            ch = sys.stdin.read(1)
            if ch in ("q", "Q", ""):
                break
            if ch == "r":
                last_refresh = 0.0
                continue
            if ch == "p" and not live_mode:
                platform_expanded = not platform_expanded
                last_refresh = 0.0
                continue
            if ch == "a" and live_mode:
                show_all = not show_all
                last_refresh = 0.0
                continue
            if ch == "\x1b" and not live_mode:
                rest = sys.stdin.read(2)
                if rest == "[A":
                    selected_cycle_idx = max(0, selected_cycle_idx - 1)
                    last_refresh = 0.0
                elif rest == "[B":
                    selected_cycle_idx = min(len(CYCLES) - 1, selected_cycle_idx + 1)
                    last_refresh = 0.0
    except KeyboardInterrupt:
        pass
    finally:
        if interactive and old_settings is not None and fd is not None:
            termios.tcsetattr(fd, termios.TCSADRAIN, old_settings)
        sys.stdout.write("\033[?25h")
        sys.stdout.write("\033[?1049l")
        sys.stdout.flush()

_TOP_LEVEL_COMMANDS = (
    "help", "init", "quickstart", "upgrade", "fleet", "uninstall", "join", "start", "home", "testbed", "tool",
    "pack", "connector", "impact", "mesh", "spike", "team", "decide", "heal",
    "audit-docs", "docs", "goal", "governs", "intent", "local", "models", "domain", "media", "scan", "workspace",
    "migrate", "rollback", "probe", "doctor", "report", "worktree", "tui", "notify", "exit",
    "repair", "sync", "configure", "identity", "type", "whoami", "events", "session",
    "harness", "agent", "exec", "gh", "watch", "swarm", "daemon", "checkpoint", "status",
    "backup", "snapshot", "state", "ops", "selftest", "config", "sentinel", "dispatch", "jobs", "relay",
    "logs", "shell", "open", "launch", "run", "story", "pm", "tpm", "score", "charter", "charters", "cost",
    "roadmap", "features", "proposal", "policy", "credit", "backlog", "quota", "schedule", "pr", "capability",
    "instructions", "marketing", "roles", "release", "release-split", "viz", "provenance",
    "backfill-capability-ratings",
    "shadow-review",
    "board", "concierge", "addon", "autonomy", "context",
    "gateway", "spec", "onboard", "eval",
)


def cmd_story_update(*args, **kwargs):
    from synlynk.db import cmd_story_update as _impl
    return _impl(*args, **kwargs)


class _LazyParserStub:
    """No-op parser returned while registering a non-selected command."""

    def add_argument(self, *args, **kwargs):
        return self

    def add_subparsers(self, *args, **kwargs):
        return self

    def add_parser(self, *args, **kwargs):
        return self

    def add_mutually_exclusive_group(self, *args, **kwargs):
        return self

    def set_defaults(self, **kwargs):
        return self


class _LazySubparsers:
    """Register only one top-level parser while retaining argparse choices."""

    def __init__(self, action, selected_command):
        self._action = action
        self._selected_command = selected_command
        stub = _LazyParserStub()
        for command in _TOP_LEVEL_COMMANDS:
            action.choices[command] = stub
            action._name_parser_map[command] = stub

    def add_parser(self, name, **kwargs):
        if self._selected_command is None or name != self._selected_command:
            return _LazyParserStub()
        self._action._name_parser_map.pop(name, None)
        parser = self._action.add_parser(name, **kwargs)
        return parser


def _invalid_command_token(message):
    """Return the rejected top-level token, in either argparse quote style."""
    prefix = "argument command: invalid choice: "
    if not message.startswith(prefix):
        return None
    rest = message[len(prefix):]
    marker = " (choose from "
    if marker in rest and rest.endswith(")"):
        rest = rest[:rest.rfind(marker)]
    if len(rest) < 2 or rest[0] not in "'\"" or rest[-1] != rest[0]:
        return None
    quote = rest[0]
    body = rest[1:-1]
    if quote == "'":
        body = body.replace("\\'", "'")
    else:
        body = body.replace('\\"', '"')
    return body


def _rewrite_unknown_command(parser, message):
    """Replace argparse's full choice dump with one close-command hint."""
    token = _invalid_command_token(message)
    if token is None:
        return None
    choices = []
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction) and action.dest == "command":
            choices = list(action.choices)
            break
    suggestion = difflib.get_close_matches(token, choices, n=1, cutoff=0.5)
    hint = f" (did you mean '{suggestion[0]}'?)" if suggestion else ""
    return f"argument command: invalid choice: '{token}'{hint}"


def _bind_unknown_command_hint(parser):
    """Suggest a command on the root parser without changing its class."""

    def error(message):
        rewritten = _rewrite_unknown_command(parser, message)
        if rewritten is not None:
            message = rewritten
        parser.print_usage(sys.stderr)
        parser.exit(2, f"{parser.prog}: error: {message}\n")

    parser.error = error


def _apply_tier0_one_line_descriptions(parser):
    """Give every tier-0 command a single-line ``--help`` description."""
    from synlynk.taxonomy import COMMAND_TAXONOMY

    root_action = next(
        (
            action
            for action in parser._actions
            if isinstance(action, argparse._SubParsersAction)
        ),
        None,
    )
    if root_action is None:
        return

    def _help_for(action, name):
        for choice in getattr(action, "_choices_actions", ()):
            if choice.dest == name and choice.help and choice.help is not argparse.SUPPRESS:
                return " ".join(str(choice.help).split())
        return ""

    for entry in COMMAND_TAXONOMY:
        if entry.get("maturity_tier") != 0:
            continue
        action = root_action
        subparser = None
        for part in entry["command"].split():
            if not isinstance(action, argparse._SubParsersAction):
                subparser = None
                break
            subparser = action.choices.get(part)
            if subparser is None or isinstance(subparser, _LazyParserStub):
                subparser = None
                break
            help_text = _help_for(action, part)
            if help_text:
                subparser.description = help_text
            action = next(
                (
                    child
                    for child in subparser._actions
                    if isinstance(child, argparse._SubParsersAction)
                ),
                None,
            )


def build_parser(selected_command=None) -> argparse.ArgumentParser:
    from synlynk._constants import CORE_FLEET

    parser = argparse.ArgumentParser(
        description="synlynk: The Universal Context Switchboard for AI Devs",
        epilog=(
            "Core commands: init, dispatch, status, jobs, decide, pr check, exec, doctor.\n"
            "Use `synlynk help --all` or `synlynk help <group>` for taxonomy-backed help."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    from synlynk._constants import VERSION, HARNESS_CAPABILITY_BASELINES

    # ``--version`` belongs to several release-facing subcommands.  It is
    # handled as an exact top-level invocation in ``main()`` so argparse does
    # not intercept ``roadmap add --version`` or ``release --version``.
    parser.add_argument(
        "--experimental",
        action="store_true",
        help="Unlock experimental prototype commands",
    )
    subparsers = parser.add_subparsers(dest="command", metavar="command")
    if selected_command is not None:
        subparsers = _LazySubparsers(subparsers, selected_command)

    from synlynk.planning.cli import configure_parser as configure_plan_parser

    configure_plan_parser(subparsers.add_parser("plan", help="Manage issue-first plans"))

    help_parser = subparsers.add_parser("help", help="Show tiered command help from the command taxonomy")
    help_parser._synlynk_skip_taxonomy = True
    from synlynk.taxonomy import HELP_GROUPS, format_capability_introductions
    help_parser.add_argument("group", nargs="?", choices=HELP_GROUPS)
    help_parser.add_argument("--all", action="store_true", help="Show every taxonomy command")

    init_parser = subparsers.add_parser("init", help="Initialize synlynk in a repository")
    init_parser.add_argument("--yes", "--non-interactive", "--auto-defaults", action="store_true",
                             dest="non_interactive",
                             help="Use safe defaults without prompting (also used when stdin is not a terminal)")
    init_parser.add_argument("--force", action="store_true",
                             help="Overwrite existing template files")
    init_parser.add_argument("--agents", default="claude,agy,codex,grok",
                             help="Comma-separated harness set to generate files for (claude,agy,codex,grok)")
    init_parser.add_argument("--mode", choices=["solo", "team"], default="solo",
                             help="Project mode written to project-docs/.synlynk_config.json")
    init_parser.add_argument("--org", default=None,
                             help="GitHub organization name (stored in .synlynk/config.json)")
    init_parser.add_argument("--repo", default=None,
                             help="GitHub repository name (stored in .synlynk/config.json)")
    init_parser.add_argument("--project-id", default=None, dest="project_id",
                             help="GitHub Projects v2 node ID (fills TODO: PROJECT_ID in harness files)")
    init_parser.add_argument("--issue-tracking", choices=["github", "state_db_only", "both"],
                             default=None,
                             help="Where bugs/stories are filed (default: GitHub when a GitHub origin exists, otherwise state DB only)")
    init_parser.add_argument("--docs-dir", default=None, dest="docs_dir",
                             help="Directory for project docs (default: project-docs). "
                                  "Use '.' for repos that keep docs at the repo root.")
    init_parser.add_argument("--wizard", action="store_true",
                             help="Run the FTUE guided setup wizard")
    init_parser.add_argument("--discover", action="store_true",
                             help="With --wizard, discover repositories beyond the current directory")
    init_parser.add_argument("--quickstart", action="store_true",
                             help="Run the 5-stage automated FTUE onboarding journey")
    init_parser.add_argument("--brownfield", action="store_true",
                             help="Run Deep Brownfield Ingestion Engine to reverse-engineer tests, linters, churn, and bootstrap 4-doc structure")
    init_parser.add_argument("--replace-generated-docs", action="store_true",
                             dest="replace_generated_docs",
                             help="Allow init/brownfield to replace generated 4-docs on a migrated ledger (off by default)")
    init_parser.add_argument("--dry-run", action="store_true", dest="dry_run",
                             help="Preview what init would write without writing anything")

    onboard_parser = subparsers.add_parser("onboard", help="Inspect and repair onboarding artifacts")
    onboard_sub = onboard_parser.add_subparsers(dest="onboard_action")
    onboard_repair_parser = onboard_sub.add_parser(
        "repair", help="Repair known #5413 onboarding artifacts (dry-run by default)"
    )
    onboard_mode = onboard_repair_parser.add_mutually_exclusive_group()
    onboard_mode.add_argument("--dry-run", action="store_true", help="Preview repairs (default)")
    onboard_mode.add_argument("--apply", action="store_true", help="Apply only conservative repairs")

    new_parser = subparsers.add_parser("new", help="Start Greenfield Guided Onboarding for a blank-canvas project")
    new_parser.add_argument("intent", nargs="?", default="", help="Project intent or description")
    new_parser.add_argument("--name", "-n", default=None, help="Target project/directory name")
    new_parser.add_argument("--fast-forward", "-f", action="store_true", help="Fast-forward genesis directly to working scaffold")
    new_parser.add_argument("--github-repo", default=None, help="GitHub repository URL or slug")
    new_parser.add_argument("--yes", "--non-interactive", action="store_true", dest="non_interactive", help="Run non-interactively")

    brainstorm_parser = subparsers.add_parser(
        "brainstorm", help="Classify this repo (Welcome Fork) and synthesize strategic goals")
    brainstorm_parser.add_argument("--path", default=".",
                                    help="Repository path to analyze (default: current directory)")
    brainstorm_parser.add_argument("--yes", "--non-interactive", action="store_true",
                                    dest="non_interactive",
                                    help="Use safe defaults without prompting")
    brainstorm_parser.add_argument("--blueprint", default=None,
                                    help="Force a Greenfield blueprint id (personal_assistant, dotfiles)")
    brainstorm_parser.add_argument("--charters", default=None,
                                    help="Comma-separated charter ids for the personal_assistant blueprint")

    brief_parser = subparsers.add_parser(
        "brief", help="Generate and save an Executive Project Brief (project-docs/brief.md)")
    brief_parser.add_argument("--path", default=".",
                               help="Repository path to analyze (default: current directory)")
    brief_parser.add_argument("--blueprint", default=None,
                               help="Force a Greenfield blueprint id (personal_assistant, dotfiles)")
    brief_parser.add_argument("--charters", default=None,
                               help="Comma-separated charter ids for the personal_assistant blueprint")

    upgrade_parser = subparsers.add_parser("upgrade", help="Check for and apply updates")
    upgrade_parser.add_argument("--dry-run", action="store_true", dest="dry_run",
                                help="Preview what would be upgraded without installing")
    upgrade_parser.add_argument(
        "--all", action="store_true", dest="all_workspaces",
        help="Plan/apply upgrades across every registered workspace (CLI-only; dry-run unless --yes)",
    )
    upgrade_parser.add_argument(
        "--yes", action="store_true", dest="yes",
        help="With --all, apply the upgrade plan (default is dry-run)",
    )
    upgrade_parser.add_argument(
        "--observe", action="store_true", dest="observe",
        help="Rung 1 observe-only workspace upgrade report (changes nothing, offline)",
    )
    upgrade_parser.add_argument(
        "--repo", default=".", dest="repo",
        help="Workspace path for --observe (default: .)",
    )

    uninstall_parser = subparsers.add_parser("uninstall", help="Clean teardown, daemon shutdown, and shim removal")
    uninstall_parser.add_argument("--force", action="store_true", help="Force complete uninstall")

    join_parser = subparsers.add_parser("join", help="Join an existing project without initializing identity")
    join_parser.add_argument("--invite", required=True,
                             help="Opaque membership invite verified by the project minter")
    subparsers.add_parser(
        "start", help="Cold-start entry point: detect new vs existing project and guide setup"
    )
    subparsers.add_parser(
        "quickstart",
        help="Detect harnesses, initialize the workspace, and dispatch a first task",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="\n".join([
            "Flags:",
            "  -h, --help  Show this help message and exit. `quickstart` accepts no other flags;",
            "              use `synlynk init --dry-run` or `synlynk dispatch --dry-run` to preview.",
            "",
            "Side effects:",
            "  - Probes installed harnesses on PATH.",
            "  - If uninitialized, creates `.synlynk/` (`workspace.json`, `config.json`, `state.db`,",
            "    `instructions.json`), `project-docs/`, and harness directive files; reuses existing",
            "    `.synlynk/` state when already initialized.",
            "  - Prompts once for a task, creates a job and isolated git worktree, and dispatches it.",
            "",
            "Capabilities:",
            *format_capability_introductions(),
        ]),
    )
    home_parser = subparsers.add_parser("home", help="Display or switch the active home harness")
    home_parser.add_argument("harness", nargs="?", choices=["claude", "agy", "codex", "grok", "local", "muse"], help="Harness to set as home")
    home_parser.add_argument("--force", action="store_true", help="Force immediate switch without draining in-progress story")

    testbed_parser = subparsers.add_parser("testbed", help="Frontier QA Acceptance and Multi-Node Soak Testbed")
    testbed_parser.add_argument("testbed_args", nargs=argparse.REMAINDER, help="Arguments passed to testbed runner")

    tool_parser = subparsers.add_parser("tool", help="Manage recommended ecosystem tools")
    tool_sub = tool_parser.add_subparsers(dest="tool_action")
    tool_install_parser = tool_sub.add_parser("install", help="Install a recommended tool")
    tool_install_parser.add_argument("tool_name", help="Name of tool to install (e.g. graphify)")

    pack_parser = subparsers.add_parser(
        "pack", help="Synthesize a context pack or query/explain Domain Pack v4 grounding graphs"
    )
    pack_parser.add_argument(
        "target", nargs="?", default="", help="Task description, story ID (e.g. story-1234), 'query', or 'explain'"
    )
    pack_parser.add_argument("node_id", nargs="?", default=None, help="Node ID for `synlynk pack explain <node>`")
    pack_parser.add_argument("--domain", default=None, help="Domain pack ID for `pack query` / `pack explain`")
    pack_parser.add_argument("--stage", default="", help="Workflow stage for `pack query`")
    pack_parser.add_argument("--task", default="", help="Task text for `pack query`")
    pack_parser.add_argument("--stack", default=None, help="Target stack ID for `pack query`")
    pack_parser.add_argument("--repo-root", default=".", help="Workspace root for manifest/pack resolution")
    pack_parser.add_argument("--budget", type=int, default=None, help="Token budget ceiling (default: 3000, 1500 for query)")
    pack_parser.add_argument("--inspect", action="store_true", help="Display token estimate breakdown by section")

    spec_parser = subparsers.add_parser(
        "spec", help="Validate and manage architecture specifications against constitutional rules"
    )
    spec_sub = spec_parser.add_subparsers(dest="spec_action")
    spec_lint_parser = spec_sub.add_parser("lint", help="Lint specification frontmatter against constitutional rules")
    spec_lint_parser.add_argument("spec_file", nargs="?", help="Specific spec markdown file to lint (optional)")
    spec_lint_parser.add_argument("--strict", action="store_true", help="Treat warnings as errors (fail-closed)")

    connector_parser = subparsers.add_parser(
        "connector", help="Catalog a product-scoped outbound connector"
    )
    connector_sub = connector_parser.add_subparsers(dest="connector_action")
    connector_add_parser = connector_sub.add_parser("add", help="Add a connector type with an explicit egress policy")
    connector_add_parser.add_argument("type_id")
    connector_add_parser.add_argument("--home-repo", required=True)
    connector_add_parser.add_argument("--reach", required=True,
                                      help="home_repo, all_product_repos, or comma-separated repo names")
    connector_add_parser.add_argument("--allow", action="append", required=True, dest="allowlist",
                                      help="Allowed external host/API target; repeat for multiple entries")
    connector_add_parser.add_argument("--protocol", required=True,
                                      choices=("api_key", "bearer_token", "basic", "oauth", "gateway"))
    connector_add_parser.add_argument("--provider", default=None,
                                      help="Optional gateway provider label; no vendor default is selected")
    connector_add_parser.add_argument("--secret-file", default=None,
                                      help="Read the connector secret from a local file (never print it)")

    impact_parser = subparsers.add_parser(
        "impact", help="Calculate blast-radius and upstream/downstream impact for a symbol or file"
    )
    impact_parser.add_argument("target", help="Symbol name or file path (e.g. get_user, synlynk/db.py)")
    impact_parser.add_argument("--depth", type=int, default=10, help="Max traversal depth (default: 10)")
    impact_parser.add_argument("--json", action="store_true", help="Output impact report as JSON")

    mesh_parser = subparsers.add_parser(
        "mesh", help="Aggregate multi-repo knowledge graphs or check sibling worktree AST conflicts"
    )
    mesh_parser.add_argument("--repos", help="Comma-separated repo paths (default: auto-discover)")
    mesh_parser.add_argument("--output", help="Path to write global graph JSON (default: ~/.synlynk/global-graph.json)")
    mesh_parser.add_argument("--conflicts", "--overlap", action="store_true", help="Detect AST collisions across sibling worktrees")
    mesh_parser.add_argument("--worktrees", help="Comma-separated list of worktree paths or branches to analyze")
    mesh_parser.add_argument("--base", default="main", help="Base ref for diff analysis (default: main)")
    mesh_parser.add_argument("--fail-on-conflict", action="store_true", help="Exit with non-zero status if AST conflicts exist")
    mesh_parser.add_argument("--json", action="store_true", help="Output report as JSON")

    spike_parser = subparsers.add_parser(
        "spike", help="Evaluate architectural candidates and generate empirical receipts"
    )
    spike_sub = spike_parser.add_subparsers(dest="spike_action")
    spike_eval_parser = spike_sub.add_parser("eval", help="Run spike evaluation benchmark")
    spike_eval_parser.add_argument("--candidate", default="graphify", help="Candidate tool or technology name")
    spike_eval_parser.add_argument("--scenario", default="codebase-exploration", help="Evaluation benchmark scenario")
    spike_eval_parser.add_argument("--baseline", default="grep-native", help="Baseline comparison tool or technique")

    team_parser = subparsers.add_parser("team", help="Team status and management")
    team_sub = team_parser.add_subparsers(dest="team_action")
    team_sub.add_parser("status", help="Show team digest: members, stories, budget")

    gc_parser = subparsers.add_parser("gc", help="Garbage collect merged worktrees and orphaned state.db shards")
    gc_parser.add_argument("--yes", action="store_true", help="Apply deletions (default is dry-run)")
    gc_parser.add_argument("--retention-days", type=int, default=14, help="Days to keep inactive shards")
    gc_parser.add_argument("--size-budget-mb", type=int, default=1024, help="Max size in MB for state.db shards before aggressive pruning")

    decide_parser = subparsers.add_parser(
        "decide", help="Convene a multi-agent panel and optionally record a Decision"
    )
    decide_parser.add_argument("topic", nargs="?", default="Executive architecture audit", help="Decision topic (quoted string)")
    decide_parser.add_argument(
        "--panel", required=False, default="claude,agy,codex,grok",
        help="Comma-separated harness names, e.g. claude,agy,codex"
    )
    decide_parser.add_argument(
        "--record", action="store_true",
        help="Write the Decision record to project-docs/decisions/"
    )
    decide_parser.add_argument(
        "--model", help="Explicit model identifier passed to every panel harness"
    )
    decide_parser.add_argument("--audit", action="store_true", help="Write an executive architecture audit brief")
    decide_parser.add_argument("--goal", dest="goal_id", help="Business Goal ID to link this decision to")
    decide_parser.add_argument("--arc", help="Roadmap arc version (e.g. v0.35.0)")
    decide_parser.add_argument("--phase", help="Roadmap phase title (e.g. 'Phase 1 - Core')")
    decide_parser.add_argument("--priority", type=int, help="Ordering priority within the roadmap phase")

    heal_parser = subparsers.add_parser("heal", help="Scan, remediate, verify, and optionally merge fixes")
    heal_parser.add_argument("--auto-merge", action="store_true", help="Merge verified pull requests")
    heal_parser.add_argument("--role", default="qa", help="Role authorized to merge verified pull requests")
    heal_parser.add_argument("--batch-size", type=int, default=1, help="Maximum findings to remediate")
    heal_parser.add_argument("--parity", action="store_true", help="Run worktree-isolated fleet parity remediation")
    heal_parser.add_argument("--magic", action="store_true", help="Run Magic PR Engine for instant zero-touch first win")
    heal_parser.add_argument("--no-pr", action="store_true", help="Skip opening PR on GitHub (local branch commit only)")
    heal_parser.add_argument("--dry-run", action="store_true", help="Print parity/magic gaps without writing files")
    heal_parser.add_argument("--branch", type=str, default=None, help="Target feature branch for parity remediation PR")
    heal_parser.add_argument("--cycles", action="store_true", help="Detect circular imports and generate refactoring stories")
    heal_parser.add_argument("--orphans", action="store_true", help="Report functions and classes with in-degree 0")
    heal_parser.add_argument("--stories", action="store_true", help="With --orphans, file stories without editing todo.md")

    docs_parser = subparsers.add_parser("docs", help="Manage the document status index")
    docs_subparsers = docs_parser.add_subparsers(dest="docs_action", required=True)
    docs_index_parser = docs_subparsers.add_parser("index", help="Generate docs/INDEX.md")
    docs_index_parser.add_argument(
        "--check", action="store_true", help="Check the index committed in HEAD without writing it"
    )
    docs_backfill_parser = docs_subparsers.add_parser("backfill", help="Propose missing document status headers")
    docs_backfill_parser.add_argument(
        "--apply", action="store_true", help="Write high-confidence headers (default: dry run)"
    )
    docs_backfill_parser.add_argument("--min-confidence", choices=("low", "medium", "high"), default="high")
    docs_links_parser = docs_subparsers.add_parser("links", help="Observe unresolved documentation paths")
    docs_links_parser.add_argument("--json", action="store_true", help="Print all findings as JSON")

    audit_docs_parser = subparsers.add_parser(
        "audit-docs", help="Detect (and optionally fix) devlog author-identity drift"
    )
    audit_docs_parser.add_argument(
        "--json", action="store_true", help="Emit findings as JSON"
    )
    audit_docs_parser.add_argument(
        "--fix", action="store_true",
        help="Merge fork findings into their canonical member devlog (unregistered findings are never auto-fixed)"
    )

    goal_parser = subparsers.add_parser("goal", help="Manage Business Goals")
    goal_sub = goal_parser.add_subparsers(dest="goal_action")
    goal_place_parser = goal_sub.add_parser("place", help="Place a goal post-launch")
    goal_place_parser.add_argument("goal_id")
    goal_place_parser.add_argument("--post-launch", action="store_true", required=True)
    goal_place_parser.add_argument("--reason", required=True)
    goal_place_parser.add_argument("--role", default="pm")
    goal_move_parser = goal_sub.add_parser("move", help="Move a phase-less goal to another arc")
    goal_move_parser.add_argument("goal_id")
    goal_move_parser.add_argument("--arc", required=True)
    goal_move_parser.add_argument("--reason", required=True)
    goal_move_parser.add_argument("--role", default="pm")
    goal_create_parser = goal_sub.add_parser("create", help="Create a Business Goal")
    goal_create_parser.add_argument("--outcome", required=True)
    goal_create_parser.add_argument("--criterion", required=True)
    goal_create_parser.add_argument("--deadline", default=None)
    goal_create_parser.add_argument("--role", default="pm")
    goal_create_parser.add_argument("--kind", choices=["feature", "loop"], default="feature", help="Goal kind: feature (default) or persistent loop")
    goal_list_parser = goal_sub.add_parser("list", help="List active goals")
    goal_list_parser.add_argument("--kind", choices=["feature", "loop"], default=None, help="Filter by goal kind")
    goal_link_parser = goal_sub.add_parser("link", help="Link a story or decision to a goal")
    goal_link_parser.add_argument("story_id", nargs="?", default=None)
    goal_link_parser.add_argument("--goal", required=True, dest="goal_id")
    goal_link_parser.add_argument("--secondary", action="store_true")
    goal_link_parser.add_argument("--decision", dest="decision_id", default=None)
    goal_sub.add_parser("status", help="Show goal completion rollup")
    goal_update_parser = goal_sub.add_parser("update", help="Update an existing goal")
    goal_update_parser.add_argument("goal_id")
    goal_update_parser.add_argument(
        "--status", choices=["active", "done", "superseded"], default=None,
        help="Set goal status",
    )

    intent_parser = subparsers.add_parser("intent", help="Capture and review intent proposals")
    intent_sub = intent_parser.add_subparsers(dest="intent_action")
    intent_capture_parser = intent_sub.add_parser("capture", help="Capture an intent proposal")
    intent_capture_parser.add_argument("text")
    intent_sub.add_parser("list", help="List captured intent proposals")
    goal_update_parser.add_argument(
        "--deadline", default=None, help="Set deadline in YYYY-MM-DD format",
    )
    goal_update_parser.add_argument(
        "--supersede-with", dest="supersede_with", default=None,
        help="Mark this goal superseded and relink its open stories to GOAL_ID",
    )
    goal_packaging_parser = goal_sub.add_parser("packaging", help="Configure goal packaging flags (gh:#5525)")
    goal_packaging_parser.add_argument("--goal", required=True, dest="goal_id", help="Target goal ID")
    goal_packaging_parser.add_argument(
        "--independent-phases", action="store_true", default=None, dest="independent_phases",
        help="Enable independent phase packaging for this goal",
    )
    goal_packaging_parser.add_argument(
        "--no-independent-phases", action="store_false", dest="independent_phases",
        help="Disable independent phase packaging for this goal",
    )

    governs_parser = subparsers.add_parser("governs", help="Manage GOVERNS lifecycle and reconciliation")
    governs_parser.add_argument("--full", action="store_true", help="Show full 7-stage internal GOVERNS FSM breakdown")
    governs_sub = governs_parser.add_subparsers(dest="governs_action")
    governs_start_parser = governs_sub.add_parser(
        "start", help="Create a GOVERNS goal and roadmap phase atomically"
    )
    governs_start_parser.add_argument("--outcome", required=True)
    governs_start_parser.add_argument("--criterion", required=True)
    governs_start_parser.add_argument("--version", default=None)
    governs_start_parser.add_argument("--phase-title", default=None, dest="phase_title")
    governs_start_parser.add_argument("--deadline", default=None)
    governs_start_parser.add_argument("--role", default="pm")
    governs_start_parser.add_argument("--kind", default="feature", choices=["feature", "loop"])
    governs_start_parser.add_argument("--unplaced", action="store_true")
    governs_start_parser.add_argument("--reason", default=None, dest="placement_reason")
    governs_audit_parser = governs_sub.add_parser(
        "audit", help="Audit explicit goal and roadmap phase coverage"
    )
    governs_audit_parser.add_argument("--strict", action="store_true")
    governs_rephase_parser = governs_sub.add_parser("rephase", help="Move a goal to a roadmap phase with an audit reason")
    governs_rephase_parser.add_argument("goal_id")
    governs_rephase_parser.add_argument("--phase-id", type=int, required=True, dest="phase_id")
    governs_rephase_parser.add_argument("--reason", required=True)
    governs_rephase_parser.add_argument("--role", default="pm")
    governs_reconcile_parser = governs_sub.add_parser("reconcile-unplaced", help="Annotate legacy unplaced goals without guessing phases")
    governs_reconcile_parser.add_argument("--role", default="pm")
    governs_sweep_parser = governs_sub.add_parser("sweep", help="Reconcile and backfill 100%% GOVERNS goal linkages and stages across workspace")
    governs_sweep_parser.add_argument("--dry-run", action="store_true", help="Calculate linkages and stage transitions without writing to state.db")
    governs_sweep_parser.add_argument("--strict", action="store_true", help="Fail with non-zero exit if any unlinked stories remain")
    governs_sweep_parser.add_argument("--verbose", action="store_true", help="Print per-story resolution details")

    local_parser = subparsers.add_parser("local", help="Manage the local (oMLX) harness")
    local_sub = local_parser.add_subparsers(dest="local_action")
    local_doctor_parser = local_sub.add_parser(
        "doctor", help="Check oMLX endpoint reachability and model roster"
    )
    local_doctor_parser.add_argument(
        "--init",
        action="store_true",
        default=False,
        help="Detect hardware tier and write pinned_model to .agents/local.json",
    )
    local_pilot_parser = local_sub.add_parser("pilot", help="Inspect and review Local pilot evidence")
    local_pilot_sub = local_pilot_parser.add_subparsers(dest="local_pilot_action")
    local_pilot_status_parser = local_pilot_sub.add_parser("status", help="Show Local pilot cohorts and controls")
    local_pilot_status_parser.add_argument("--json", action="store_true", dest="json_output")
    local_pilot_start_parser = local_pilot_sub.add_parser(
        "review-start", help="Create the selected reviewer factual brief"
    )
    local_pilot_start_parser.add_argument("job_id")
    local_pilot_record_parser = local_pilot_sub.add_parser(
        "record-review", help="Record the selected reviewer factual verdict"
    )
    local_pilot_record_parser.add_argument("job_id")
    local_pilot_record_parser.add_argument("--reviewer", required=True)
    local_pilot_record_parser.add_argument("--verdict", choices=["accept", "reject"], required=True)
    local_pilot_record_parser.add_argument("--rationale", required=True)
    local_pilot_resume_parser = local_pilot_sub.add_parser(
        "resume", help="Interactively preflight and resume the fixed Local validation lane"
    )
    local_pilot_resume_parser.add_argument("--remediation-ref", required=True)
    local_pilot_resume_parser.add_argument("--verification-ref", required=True)

    gateway_parser = subparsers.add_parser("gateway", help="Manage external model gateways")
    gateway_sub = gateway_parser.add_subparsers(dest="gateway_cmd")
    probe_gateway_parser = gateway_sub.add_parser("probe", help="Test gateway connectivity")
    probe_gateway_parser.add_argument(
        "--gateway", default=None,
        help="Name of gateway to probe (default: all enabled)",
    )
    probe_gateway_parser.add_argument(
        "--config", default=".synlynk/registry.json",
        help="Path to registry.json",
    )
    dispatch_gateway_parser = gateway_sub.add_parser(
        "dispatch", help="Send a prompt through OpenRouter"
    )
    dispatch_gateway_parser.add_argument("--model", required=True, help="Primary OpenRouter model ID")
    dispatch_gateway_parser.add_argument("--prompt", required=True, help="User prompt to send")
    dispatch_gateway_parser.add_argument(
        "--config", default=".synlynk/registry.json",
        help="Path to registry.json",
    )

    models_parser = subparsers.add_parser("models", help="Inspect and discover the model registry")
    models_sub = models_parser.add_subparsers(dest="models_action")
    models_list_parser = models_sub.add_parser("list", help="List registered models")
    models_list_parser.add_argument("--json", action="store_true", dest="json_output")
    models_show_parser = models_sub.add_parser("show", help="Show one registered model")
    models_show_parser.add_argument("model_id")
    models_show_parser.add_argument("--json", action="store_true", dest="json_output")
    models_discover_parser = models_sub.add_parser("discover", help="Probe installed harnesses and local runtimes")
    models_discover_parser.add_argument("--json", action="store_true", dest="json_output")

    domain_parser = subparsers.add_parser("domain", help="Inspect Domain Pack v2 configuration")
    domain_sub = domain_parser.add_subparsers(dest="domain_action")
    domain_sub.add_parser("list", help="List active and available domain packs")
    domain_inspect_parser = domain_sub.add_parser("inspect", help="Inspect one domain pack")
    domain_inspect_parser.add_argument("domain_id")
    domain_sub.add_parser("status", help="Show the compiled workspace Domain-Graph status")
    from synlynk.domain_cli import add_lifecycle_commands

    add_lifecycle_commands(domain_sub)

    media_parser = subparsers.add_parser("media", help="Manage and generate media assets")
    media_sub = media_parser.add_subparsers(dest="media_action")
    media_generate_parser = media_sub.add_parser("generate", help="Generate SVG diagrams and OpenGraph preview cards")
    media_generate_parser.add_argument("--type", choices=["all", "diagram", "og-card", "svg", "og"], default="all", help="Media type to generate")
    media_generate_parser.add_argument("--title", default="Autonomous Growth & Marketing Engine", help="Title for media asset")
    media_generate_parser.add_argument("--output", "-o", default=None, help="Output file or directory path")

    scan_parser = subparsers.add_parser(
        "scan", help="Scan workspace environment (repos, harnesses, agents, skills)")
    scan_parser.add_argument("--deep", action="store_true",
                             help="Full source-tree walk: populate state.db + source-map.md")
    scan_parser.add_argument("--status", action="store_true",
                             help="Show source-skeleton cache status")
    scan_parser.add_argument("--refresh", action="store_true",
                             help="Re-run workspace scan on existing workspace")
    scan_parser.add_argument("--add", default=None, dest="add_path", metavar="PATH",
                             help="Add a repo path to the current workspace")
    scan_parser.add_argument("--remove", default=None, dest="remove_path", metavar="PATH",
                             help="Remove a repo path from the current workspace")
    scan_parser.add_argument("--dry-run", action="store_true", dest="dry_run",
                             help="Preview changes without writing")
    scan_parser.add_argument("--workspace", default=None, dest="workspace_name",
                             help="Workspace name (default: inferred from parent dir)")
    scan_parser.add_argument("--no-tui", action="store_true",
                             help="Print a text summary instead of the interactive TUI")

    workspace_parser = subparsers.add_parser("workspace", help="Manage product workspace repositories")
    workspace_sub = workspace_parser.add_subparsers(dest="workspace_action")
    workspace_add_repo = workspace_sub.add_parser(
        "add-repo", help="Register this clone; human still adds the repo in the GitHub install UI"
    )
    workspace_add_repo.add_argument("nwo", nargs="?", help="GitHub name-with-owner, for example org/api")

    migrate_parser = subparsers.add_parser(
        "migrate", help="Migrate project-docs markdown into state.db and .synlynk/project-docs"
    )
    migrate_parser.add_argument("--dry-run", action="store_true", dest="dry_run",
                                help="Preview migration without writing")
    migrate_parser.add_argument("--recover", action="store_true",
                                help="Re-import from .synlynk/project-docs")
    migrate_parser.add_argument("--setup-dr", action="store_true", dest="setup_dr",
                                help="Configure a DR sync path for mirroring")

    rollback_parser = subparsers.add_parser(
        "rollback", help="Undo the last init/migrate/upgrade if something went wrong"
    )
    rollback_group = rollback_parser.add_mutually_exclusive_group()
    rollback_group.add_argument("--last", action="store_true",
                                help="Roll back the most recent checkpoint (default)")
    rollback_group.add_argument("--op-id", default=None, dest="op_id",
                                help="Roll back a specific archived checkpoint by op-id")
    rollback_group.add_argument("--clear", action="store_true",
                                help="Discard the current checkpoint without restoring")

    probe_parser = subparsers.add_parser(
        "probe", help="Probe harness capability and record compatibility"
    )
    probe_parser.add_argument(
        "--harness", "--agent", default=None, dest="harness",
        help="Probe a single harness instead of all known harnesses (--agent is deprecated, use --harness)",
    )
    probe_parser.add_argument(
        "--no-fence", action="store_true", dest="no_fence",
        help="Probe harness capabilities without rewriting capability fences in directive files",
    )
    probe_parser.add_argument(
        "--deps", action="store_true",
        help="Probe required dependencies and harness authentication",
    )

    fleet_parser = subparsers.add_parser("fleet", help="Manage onboarding fleet templates")
    fleet_sub = fleet_parser.add_subparsers(dest="fleet_action")
    fleet_sub.add_parser("list", help="List available fleet templates")
    fleet_apply_parser = fleet_sub.add_parser("apply", help="Apply a fleet template to this repository")
    fleet_apply_parser.add_argument("template", help="Fleet template name")
    fleet_apply_parser.add_argument(
        "--dry-run", action="store_true", dest="dry_run",
        help="Print the template role table without writing configuration",
    )

    doctor_parser = subparsers.add_parser("doctor", help="Run health checks on your synlynk installation")
    doctor_parser.add_argument("--fix", default=None,
                               help="Apply a targeted remediation (agy, roadmap, or cli)")
    doctor_parser.add_argument("--yes", action="store_true",
                               help="Write the proposed remediation without prompting")
    doctor_parser.add_argument("--live-probe", action="store_true",
                               help="Execute live in-sandbox gh-write probe during health checks")
    doctor_parser.add_argument("--readiness", action="store_true",
                               help="Evaluate and display the consolidated 4-point fleet readiness matrix")
    doctor_parser.add_argument("--gateway-smoke", metavar="PROFILE",
                               help="Run a live Codex smoke test using a gateway_profiles config entry")
    doctor_parser.add_argument("--provision", action="store_true",
                               help="Provision recommended ecosystem tools if missing")
    doctor_parser.add_argument("--version", action="store_true",
                               help="Report read-only version-authority status")

    report_parser = subparsers.add_parser(
        "report", help="File a redacted, previewed bug report"
    )
    report_parser.add_argument(
        "--last",
        action="store_true",
        help="Build the report from the most recent failed command (Part 2)",
    )
    report_parser.add_argument(
        "--clear-flight",
        action="store_true",
        dest="clear_flight",
        help="Delete the local flight-recorder buffer (Part 2)",
    )

    worktree_parser = subparsers.add_parser(
        "worktree", help="Audit and clean up stale git worktrees/branches"
    )
    worktree_sub = worktree_parser.add_subparsers(dest="worktree_action")
    worktree_audit_parser = worktree_sub.add_parser(
        "audit", help="Report worktree safety classification (read-only)"
    )
    worktree_audit_parser.add_argument(
        "--json", action="store_true", dest="json_output",
        help="Output machine-readable JSON"
    )
    worktree_clean_parser = worktree_sub.add_parser(
        "clean", help="Remove SAFE worktrees/branches (dry-run unless --apply)"
    )
    worktree_clean_parser.add_argument(
        "--apply", action="store_true",
        help="Actually remove SAFE items (default is dry-run)"
    )
    worktree_clean_parser.add_argument(
        "--json", action="store_true", dest="json_output",
        help="Output machine-readable JSON"
    )
    worktree_clean_parser.add_argument(
        "--prune-siblings", action="store_true", default=False,
        help="Detect and prune patch-equivalent sibling branches (e.g. squash-merged branches)"
    )

    tui_parser = subparsers.add_parser("tui", help="Launch the curses terminal UI")
    tui_parser.set_defaults(
        func=lambda args: __import__("synlynk.tui", fromlist=["main"]).main()
    )

    notify_parser = subparsers.add_parser("notify", help="Run a BYOUX notifier")
    notify_sub = notify_parser.add_subparsers(dest="notify_command")
    slack_parser = notify_sub.add_parser("slack", help="Post uxcore events to a Slack Incoming Webhook")
    slack_parser._synlynk_skip_taxonomy = True
    slack_parser.add_argument("--webhook-url", required=True, help="Slack Incoming Webhook URL")
    slack_parser.set_defaults(
        func=lambda args: __import__(
            "synlynk.notifiers.slack", fromlist=["main"]
        ).main(args.webhook_url)
    )

    exit_parser = subparsers.add_parser(
        "exit", help="Remove synlynk from this repository (reversible via repair)")
    exit_parser.add_argument(
        "--confirm", action="store_true",
        help="Execute removal (default is dry-run)")
    exit_parser.add_argument(
        "--remove-docs", action="store_true", dest="remove_docs",
        help="Also remove project-docs/ directory (destructive)")

    repair_parser = subparsers.add_parser(
        "repair", help="Remove and re-initialize synlynk using current configuration")
    repair_parser.add_argument(
        "--confirm", action="store_true",
        help="Execute repair (default is dry-run)")

    sync_parser = subparsers.add_parser(
        "sync", help="Propagate updated synlynk artifacts without full re-init")
    sync_parser.add_argument(
        "--confirm", action="store_true",
        help="Execute sync (default is dry-run)")
    sync_parser.add_argument(
        "--repair-sops", action="store_true", dest="repair_sops",
        help="Re-inject missing SOP sections into directive files")
    sync_parser.add_argument(
        "--daily", action="store_true",
        help="Trigger or preview the Daily Sync morning standup briefing")
    sync_parser.add_argument(
        "--json", action="store_true",
        help="Output raw daily sync JSON payload")

    configure_parser = subparsers.add_parser(
        "configure", help="Configure synlynk components")
    configure_sub = configure_parser.add_subparsers(dest="configure_target")
    agent_configure_parser = configure_sub.add_parser(
        "agent", help="Configure a specific agent's harness")
    agent_configure_parser.add_argument("name", help="Agent name (claude, agy, codex, grok)")
    agent_configure_parser.add_argument(
        "--flag", action="append", default=[], metavar="KEY=VAL",
        help="Set a dispatch flag override (repeatable)")
    agent_configure_parser.add_argument(
        "--env", action="append", default=[], metavar="KEY=VAL",
        help="Set an env var override (repeatable)")
    agent_configure_parser.add_argument(
        "--network-dep", action="append", default=[], metavar="HOST:PORT",
        help="Add a required network endpoint (repeatable)")

    openrouter_configure_parser = configure_sub.add_parser(
        "openrouter", help="Configure OpenRouter BYOK model gateway")
    openrouter_configure_parser.add_argument(
        "--key", "--api-key", dest="key", default=None,
        help="OpenRouter API key (OPENROUTER_API_KEY)")
    openrouter_configure_parser.add_argument(
        "--models", default=None,
        help="Comma-separated model IDs in attempt order (e.g. anthropic/claude-sonnet-4,openai/gpt-4o)")
    openrouter_configure_parser.add_argument(
        "--base-url", default=None,
        help="Custom OpenAI-compatible base URL (default: https://openrouter.ai/api/v1)")
    openrouter_configure_parser.add_argument(
        "--disable", action="store_true",
        help="Disable OpenRouter gateway dispatch")
    openrouter_configure_parser.add_argument(
        "--probe", action="store_true",
        help="Probe gateway connectivity after configuring")
    openrouter_configure_parser.add_argument(
        "--config", default=".synlynk/registry.json",
        help="Path to registry.json")

    identity_parser = subparsers.add_parser("identity", help="Manage synlynk agent identity")
    identity_sub = identity_parser.add_subparsers(dest="identity_action")
    identity_init_parser = identity_sub.add_parser("init", help="Create local Ed25519 identity key")
    identity_init_parser.add_argument(
        "--role", "--type", dest="role",
        default=None,
        help="Provision a GitHub App for a specific role",
    )
    identity_init_parser.add_argument(
        "--pack", default="software-product",
        choices=("software-product", "studio", "agency"),
        help="Canonical type pack to seed",
    )
    type_parser = subparsers.add_parser("type", help="Manage product identity types")
    type_sub = type_parser.add_subparsers(dest="type_action")
    type_create_parser = type_sub.add_parser("create", help="Create a specialist type")
    type_create_parser.add_argument("type_id")
    type_create_parser.add_argument("--kind", required=True)
    type_seed_parser = type_sub.add_parser("seed", help="Seed canonical types from an industry pack")
    type_seed_parser.add_argument("--pack", required=True,
                                  choices=("software-product", "studio", "agency"))
    type_relabel_parser = type_sub.add_parser("relabel", help="Change an organigram label without reminting")
    type_relabel_parser.add_argument("type_id")
    type_relabel_parser.add_argument("label")
    identity_sub.add_parser("list", help="List provisioned role identities")
    identity_revoke_parser = identity_sub.add_parser("revoke", help="Revoke a role's local GitHub App credential material")
    identity_revoke_parser.add_argument("--role", required=True)
    identity_whoami_p = identity_sub.add_parser("whoami", help="Show active 3-tier identity attribution")
    identity_whoami_p.add_argument("--user", help="Explicit user attribution")
    identity_whoami_p.add_argument("--role", help="Explicit role charter")
    identity_whoami_p.add_argument("--harness", help="Explicit harness backend")
    identity_whoami_p.add_argument("--json", action="store_true", help="Output identity attribution as JSON")
    identity_sub.add_parser("triplet", help="Show active 3-tier identity attribution")
    identity_sub.add_parser("show", help="Show active 3-tier identity attribution")

    whoami_parser = subparsers.add_parser(
        "whoami", help="Show active 3-tier identity attribution (<@user, role, harness>)"
    )
    whoami_parser.add_argument("--user", help="Explicit user attribution")
    whoami_parser.add_argument("--role", help="Explicit role charter")
    whoami_parser.add_argument("--harness", help="Explicit harness backend")
    whoami_parser.add_argument("--json", action="store_true", help="Output identity attribution as JSON")

    events_parser = subparsers.add_parser("events", help="Inspect the GOVERNS event bus")
    events_sub = events_parser.add_subparsers(dest="events_action")
    events_tail_parser = events_sub.add_parser("tail", help="Print recent GOVERNS events, newest first")
    events_tail_parser.add_argument(
        "--type",
        dest="event_type",
        default=None,
        help="Filter to one event type (e.g. job_terminal, review_submitted, pr_merged)",
    )
    events_tail_parser.add_argument(
        "--limit",
        type=int,
        default=20,
        help="Maximum number of events to show (default 20)",
    )

    session_parser = subparsers.add_parser("session", help="Manage work-envelope sessions")
    session_sub = session_parser.add_subparsers(dest="session_action")
    session_open_parser = session_sub.add_parser("open", help="Open a new session")
    session_open_parser.add_argument("--title", required=True, help="Short description of this session's work")
    session_open_parser.add_argument("--goal", dest="goal_id", default=None, help="Link to an existing goal_id")
    session_sub.add_parser("status", help="Show the active session and its evidence")
    session_sub.add_parser("checkpoint", help="Reconcile jobs/devlog entries since the last checkpoint")
    session_close_parser = session_sub.add_parser("close", help="Close the active session")
    session_close_parser.add_argument(
        "--disposition", required=True,
        choices=["goal_progress", "maintenance", "exploration", "parked", "needs_attribution"],
        help="What this session's work amounted to",
    )
    session_close_parser.add_argument("--summary", default=None, help="One-line closing summary")
    session_bearings_parser = session_sub.add_parser("bearings", help="Display or inject canonical session bearings card")
    session_bearings_parser.add_argument("--inject", metavar="FILE", help="Inject or update bearings card in target markdown file")

    bearings_parser = subparsers.add_parser("bearings", help="Display or inject canonical constitutional session bearings card")
    bearings_parser.add_argument("--inject", metavar="FILE", help="Inject or update bearings card in target markdown file")

    harness_parser = subparsers.add_parser("harness", help="Manage and run autopilot harnesses")
    harness_sub = harness_parser.add_subparsers(dest="harness_action")
    harness_add_parser = harness_sub.add_parser("add", help="Retrofit an on-PATH harness into this project")
    harness_add_parser.add_argument("name", help="Harness binary name on PATH")
    harness_configure_parser = harness_sub.add_parser(
        "configure", help="Interactively write .agents/<name>.json context profile"
    )
    harness_configure_parser.add_argument("name", help="Harness name: claude, agy, codex, grok")
    harness_run_parser = harness_sub.add_parser("run", help="Run a named harness once")
    harness_run_parser.add_argument("name", help="Harness name (matches .agents/<name>.json)")
    harness_run_parser.add_argument("--dry-run", action="store_true", dest="dry_run",
                                  help="Collect signals and print findings; no dispatch/issue/PR")
    harness_run_parser.add_argument("--install-cron", action="store_true", dest="install_cron",
                                  help="Install local crontab entry for this harness")
    harness_sub.add_parser("list", help="List .agents/ configs and last run status")
    harness_onboard_parser = harness_sub.add_parser("onboard", help="Discover a harness's CLI shape and write its manifest")
    harness_onboard_parser.add_argument("--harness", required=True)
    harness_probe_parser = harness_sub.add_parser("probe", help="Read or re-discover a harness manifest")
    harness_probe_parser.add_argument("--harness", required=True)
    harness_probe_parser.add_argument("--discover", action="store_true",
        help="Re-run discovery instead of reading the existing manifest")

    agent_parser = subparsers.add_parser("agent", help="Manage workspace agents (roles/charters)")
    agent_parser._synlynk_skip_taxonomy = True
    agent_sub = agent_parser.add_subparsers(dest="agent_action")

    agent_init_parser = agent_sub.add_parser("init", help="Create a new workspace agent for a role")
    agent_init_parser.add_argument("role", choices=[
        "dev", "qa", "pm", "architect", "tpm", "designer", "marketing", "synlynk-bot",
    ], help="Org-chart role for this agent")

    agent_sub.add_parser("list", help="List all registered workspace agents")

    agent_show_parser = agent_sub.add_parser("show", help="Show one agent's details and charter")
    agent_show_parser.add_argument("id_or_alias", help="Agent ID or alias (e.g. role slug)")

    agent_edit_parser = agent_sub.add_parser("edit", help="Propose a new charter revision")
    agent_edit_parser.add_argument("id_or_alias", help="Agent ID or alias (e.g. role slug)")
    agent_edit_parser.add_argument("--charter", required=True,
        help="Path to new charter content, or '-' to read from stdin")

    agent_sync_routing_parser = agent_sub.add_parser(
        "sync-routing", help="Regenerate an agent's dispatch_routing frontmatter from policy.json"
    )
    agent_sync_routing_parser.add_argument("id_or_alias", help="Agent ID or alias (e.g. role slug)")

    agent_disable_parser = agent_sub.add_parser("disable", help="Disable a workspace agent")
    agent_disable_parser.add_argument("id_or_alias", help="Agent ID or alias (e.g. role slug)")

    agent_activate_parser = agent_sub.add_parser(
        "activate", help="Register a known role as a real dispatchable agent"
    )
    agent_activate_parser.add_argument("role", help="Role slug to activate")

    agent_deprecate_parser = agent_sub.add_parser(
        "deprecate", help="Disable a role's agent record and revoke its GitHub App identity"
    )
    agent_deprecate_parser.add_argument("role", help="Role slug to deprecate")

    exec_parser = subparsers.add_parser("exec", help="Execute an AI CLI with synlynk context")
    exec_parser.add_argument("cmd", nargs=argparse.REMAINDER, help="Command to execute")
    exec_parser.add_argument("--force", action="store_true",
                             help="Bypass CRITICAL sentinel gate")

    gh_parser = subparsers.add_parser(
        "gh",
        help="Run gh as a role-scoped GitHub App (not host nikhilsoman)",
    )
    gh_parser.add_argument(
        "--role",
        required=False,
        help="Workspace role whose App token to use (qa, pm, dev, ...)",
    )
    gh_parser.add_argument(
        "--shim-env",
        action="store_true",
        help="Install the raw-gh harness shim and print PATH and SYNLYNK_GH_ROLE exports",
    )
    gh_parser.add_argument(
        "--shim-install",
        action="store_true",
        help="Install the raw-gh harness shim",
    )
    gh_parser.add_argument(
        "gh_args",
        nargs=argparse.REMAINDER,
        help="Arguments passed to gh (put -- before gh flags)",
    )

    watch_parser = subparsers.add_parser("watch", help="Live workspace HUD (synlynk watch)")
    watch_parser.add_argument(
        "action", nargs="?", choices=["start", "stop", "status", "restart"],
        default=None, help="Watch daemon control action (start, stop, status, restart)",
    )
    watch_parser.add_argument("--live", action="store_true",
                              help="Active-job stream mode (3s refresh, no sidebar)")

    swarm_parser = subparsers.add_parser("swarm", help="Manage ephemeral swarm runners")
    swarm_sub = swarm_parser.add_subparsers(dest="swarm_action")
    swarm_dispatch = swarm_sub.add_parser("dispatch", help="Provision an ephemeral runner batch")
    swarm_dispatch.add_argument("--driver", choices=("local", "fly", "hetzner"), default="local")
    swarm_dispatch.add_argument("--batch-size", type=int, default=1)
    swarm_dispatch.add_argument("--task", default="true")
    swarm_lease = swarm_sub.add_parser("lease", help="Lease, inspect, or destroy dedicated swarm hosts")
    swarm_lease.add_argument("lease_action", nargs="?", choices=("dispatch", "list", "destroy"), default=None)
    swarm_lease.add_argument("--epic", required=False, help="Governing epic or goal ID")
    swarm_lease.add_argument("--driver", choices=("hetzner", "fly", "local"), default="hetzner")
    swarm_lease.add_argument("--size", choices=("auto", "small", "medium", "large", "arm_large"), default="auto")
    swarm_lease.add_argument("--nodes", type=int, default=1, help="Number of nodes for striped queue-drain")
    swarm_lease.add_argument("--drain-on-empty", action="store_true", help="Auto-destruct node when queue is drained")
    swarm_lease.add_argument("--relay", action="store_true", help="Dispatch through centralized Synlynk Relay")
    swarm_lease.add_argument("--watch", action="store_true", help="Stream telemetry until lease completion")
    swarm_lease.add_argument("runner_id", nargs="?", help="Lease ID for the destroy action")
    swarm_lease.add_argument("--all", action="store_true", help="Apply list/destroy to all active leases")
    swarm_status = swarm_sub.add_parser("status", help="Show swarm runner status")
    swarm_status.add_argument("--all", action="store_true")
    swarm_destroy = swarm_sub.add_parser("destroy", help="Destroy swarm runners")
    swarm_destroy.add_argument("runner_id", nargs="?")
    swarm_destroy.add_argument("--all", action="store_true")

    daemon_parser = subparsers.add_parser("daemon", help="Manage the always-on context daemon")
    daemon_parser.add_argument(
        "action", nargs="?", choices=["start", "stop", "status", "restart", "run"],
        help="Daemon action"
    )
    daemon_parser.add_argument(
        "--install-service", action="store_true", dest="install_service",
        help="Register daemon with launchd (macOS) / systemd (Linux) / crontab (fallback)"
    )
    daemon_parser.add_argument(
        "--uninstall-service", action="store_true", dest="uninstall_service",
        help="Deregister daemon service"
    )
    daemon_parser.add_argument(
        "--autonomous", action="store_true",
        help="Enable the continuous heal and TPM sweep loop"
    )

    subparsers.add_parser("checkpoint",
                          help="Archive done tasks, refresh context, emit telemetry")

    status_parser = subparsers.add_parser("status", help="Show project state dashboard")
    status_parser.add_argument("--json", action="store_true", dest="json_output",
                               help="Output machine-readable JSON")
    status_parser.add_argument("--platform", action="store_true", dest="platform",
                               help="Show platform infrastructure health instead of ecosystem status")

    backup_parser = subparsers.add_parser(
        "backup", help="Create or verify SQLite-consistent state.db DR snapshots"
    )
    backup_sub = backup_parser.add_subparsers(dest="backup_action")
    backup_create = backup_sub.add_parser("create", help="Create an integrity-checked local snapshot")
    backup_create.add_argument("--source", default=None, help="Source state.db path")
    backup_create.add_argument("--output-dir", default=None, dest="output_dir")
    backup_create.add_argument("--label", default="state")
    backup_verify = backup_sub.add_parser("verify", help="Verify a snapshot")
    backup_verify.add_argument("snapshot")
    backup_encrypt = backup_sub.add_parser(
        "encrypt", help="Encrypt a verified snapshot for off-machine retention"
    )
    backup_encrypt.add_argument("snapshot")
    backup_encrypt.add_argument("--recipient", required=True, help="GPG public-key recipient")
    backup_encrypt.add_argument("--output-dir", default=None, dest="output_dir")
    backup_package = backup_sub.add_parser(
        "package", help="Create an encrypted provider-neutral DR package"
    )
    backup_package.add_argument("--source", default=None, help="Source state.db path")
    backup_package.add_argument("--output-dir", default=None, dest="output_dir")
    backup_package.add_argument("--label", default="state")
    backup_package.add_argument(
        "--recipient", required=True, help="GPG public-key recipient"
    )
    backup_verify_encrypted = backup_sub.add_parser(
        "verify-encrypted", help="Decrypt and verify an encrypted snapshot"
    )
    backup_verify_encrypted.add_argument("snapshot")
    backup_verify_encrypted.add_argument(
        "--keychain-service",
        default=None,
        help="macOS Keychain service containing the GPG passphrase",
    )

    snapshot_parser = subparsers.add_parser(
        "snapshot", help="Rung-0 read-only inventory and restorable backup (gh:#6470)"
    )
    snapshot_sub = snapshot_parser.add_subparsers(dest="snapshot_action")
    snapshot_inventory = snapshot_sub.add_parser(
        "inventory", help="Read-only inventory; never writes to the target"
    )
    snapshot_inventory.add_argument("--target", default=".", help="Workspace target path")
    snapshot_inventory.add_argument("--json", action="store_true", dest="json_output")
    snapshot_backup = snapshot_sub.add_parser(
        "backup", help="Back up state and config outside the target"
    )
    snapshot_backup.add_argument("--target", default=".", help="Workspace target path")
    snapshot_backup.add_argument("--backup-dir", required=True, dest="backup_dir")
    snapshot_backup.add_argument("--json", action="store_true", dest="json_output")
    snapshot_verify = snapshot_sub.add_parser(
        "verify", help="Verify a rung-0 backup"
    )
    snapshot_verify.add_argument("--backup-dir", required=True, dest="backup_dir")
    snapshot_restore = snapshot_sub.add_parser(
        "restore", help="Dry-run (default) or apply a restore from a backup"
    )
    snapshot_restore.add_argument("--backup-dir", required=True, dest="backup_dir")
    snapshot_restore.add_argument("--target", default=".", help="Workspace target path")
    snapshot_restore.add_argument("--json", action="store_true", dest="json_output")
    snapshot_restore.add_argument("--apply", action="store_true",
                                  help="Actually write the restore (default is dry-run)")

    state_parser = subparsers.add_parser(
        "state", help="Inspect canonical and legacy state DB artifacts"
    )
    state_sub = state_parser.add_subparsers(dest="state_action")
    state_inventory = state_sub.add_parser(
        "inventory", help="Read-only inventory with hashes and integrity checks"
    )
    state_inventory.add_argument("--json", action="store_true", dest="json_output")
    state_inventory.add_argument(
        "--all", action="store_true", dest="all_artifacts",
        help="Include the full ~/.synlynk legacy/quarantine/backup tree",
    )
    state_inventory.add_argument(
        "--reconcile", default=None, dest="reconcile_slug", metavar="SLUG",
        help="Plan (default) or apply merging matched legacy shards into workspace SLUG's state.db",
    )
    state_inventory.add_argument(
        "--apply", action="store_true",
        help="Actually write the reconcile merge (default is dry-run plan only)",
    )
    state_inventory.add_argument(
        "--ignore-conflicts", action="store_true", dest="ignore_conflicts",
        help="Skip conflicting story rows instead of refusing to apply",
    )
    state_inventory.add_argument(
        "--cutoff-days", type=int, default=None, dest="cutoff_days", metavar="N",
        help="With --reconcile, skip matched shards whose staleness exceeds N days",
    )
    state_promote = state_sub.add_parser("promote", help="Promote a verified DB without overwriting canonical state")
    state_promote.add_argument("source")
    state_promote.add_argument("destination")
    state_promote.add_argument("--slug", required=True)
    state_promote.add_argument("--product-id", default=None, dest="product_id")
    state_quarantine = state_sub.add_parser("quarantine", help="Plan or apply read-only quarantine for a legacy DB")
    state_quarantine.add_argument("path")
    state_quarantine.add_argument("--slug", required=True)
    state_quarantine.add_argument("--root", default=None)
    state_quarantine.add_argument("--apply", action="store_true")
    state_restore = state_sub.add_parser("restore", help="Validate or explicitly restore a canonical DB snapshot")
    state_restore.add_argument("snapshot")
    state_restore.add_argument("destination")
    state_restore.add_argument("--slug", required=True)
    state_restore.add_argument("--product-id", default=None, dest="product_id")
    state_restore.add_argument("--archive-root", default=None, dest="archive_root")
    state_register = state_sub.add_parser(
        "register", help="Register an existing canonical DB after an integrity check"
    )
    state_register.add_argument("--slug", required=True)
    state_register.add_argument("--path", required=True)
    state_register.add_argument("--product-id", default=None, dest="product_id")
    state_restore.add_argument("--apply", action="store_true")

    registry_parser = subparsers.add_parser("registry", help="Manage the product registry")
    registry_sub = registry_parser.add_subparsers(dest="registry_action")
    registry_prune = registry_sub.add_parser("prune", help="Remove entries with missing repository paths")
    registry_prune.add_argument("--dry-run", action="store_true", help="Report dead entries without removing them")

    ops_parser = subparsers.add_parser(
        "ops",
        help="Cross-repo platform operations report (jobs, costs, LIVE, hygiene)",
    )
    ops_sub = ops_parser.add_subparsers(dest="ops_action")
    ops_report = ops_sub.add_parser(
        "report",
        help="Full-environment ops report for this machine (not single-repo fleet hygiene)",
    )
    ops_report.add_argument(
        "--hours",
        type=int,
        default=24,
        help="Lookback window in hours (default 24)",
    )
    ops_report.add_argument(
        "--json",
        action="store_true",
        dest="json_output",
        help="Machine-readable JSON",
    )

    selftest_parser = subparsers.add_parser(
        "selftest",
        help="Exercise every synlynk command (dry by default; --live runs against a real scratch repo)",
    )
    selftest_parser.add_argument(
        "--live", action="store_true",
        help="Run against a real throwaway git repo, including real paid-harness-CLI invocations, capped at $2 total spend",
    )
    selftest_parser.add_argument(
        "--matrix", action="store_true",
        help="Run fleet operability matrix (dry by default; combine with --live for paid cells)",
    )
    selftest_parser.add_argument(
        "--budget", type=float, default=None,
        help="Live matrix budget USD (default 10 when --matrix --live)",
    )
    selftest_parser._synlynk_skip_taxonomy = True

    config_parser = subparsers.add_parser("config", help="Manage synlynk config")
    config_sub = config_parser.add_subparsers(dest="config_action")
    config_set_parser = config_sub.add_parser("set", help="Set a config key")
    config_set_parser.add_argument("key")
    config_set_parser.add_argument("value")
    nudges_parser = config_sub.add_parser(
        "nudges", help="Control workspace-agent nudges"
    )
    nudges_parser.add_argument("state", choices=["on", "off", "reset"])

    sentinel_parser = subparsers.add_parser("sentinel",
                                             help="View and manage sentinel alerts")
    sentinel_sub = sentinel_parser.add_subparsers(dest="sentinel_action")
    sentinel_sub.add_parser("list", help="List all active sentinel alerts")
    sentinel_clear_parser = sentinel_sub.add_parser("clear", help="Clear sentinel alerts")
    sentinel_clear_parser.add_argument("--severity",
                                       choices=["CRITICAL", "WARN", "INFO"],
                                       help="Clear only alerts of this severity")
    sentinel_clear_parser.add_argument("--code",
                                       help="Clear only alerts with this code")

    maintainer_parser = subparsers.add_parser("maintainer",
                                              help="Workspace maintainer operations and sentinel triage")
    maintainer_sub = maintainer_parser.add_subparsers(dest="maintainer_action")
    maintainer_triage_parser = maintainer_sub.add_parser("triage", help="Triage active sentinel alerts")
    maintainer_triage_parser.add_argument("--max-age-days", type=int, default=7, help="Max age in days to consider")
    maintainer_probe_parser = maintainer_sub.add_parser("probe", help="Probe reproduction for an alert code")
    maintainer_probe_parser.add_argument("--code", required=True, help="Alert code to probe")
    maintainer_sweep_parser = maintainer_sub.add_parser(
        "sweep", help="Report or refresh the code graph, warm cache, and federated mesh")
    maintainer_sweep_parser.add_argument(
        "--refresh-graph", action="store_true",
        help="Rebuild the graph for HEAD. Without this flag, sweep only prints the plan.",
    )
    maintainer_burndown_parser = maintainer_sub.add_parser(
        "burndown", help="Execute backlog burndown sweep to close remediated issues and cluster remaining work")
    maintainer_burndown_parser.add_argument(
        "--dry-run", action="store_true", default=False,
        help="Dry run without closing issues on GitHub",
    )
    maintainer_burndown_parser.add_argument(
        "--limit", type=int, default=50,
        help="Max open issues to inspect",
    )
    maintainer_wake_parser = maintainer_sub.add_parser(
        "wake", help="Run Maintainer's autonomous wake cycle: sentinel triage, backlog burndown, mesh sweep")


    dispatch_parser = subparsers.add_parser(
        "dispatch", help="Dispatch a harness to run a task in the background")
    known_agents = sorted(HARNESS_CAPABILITY_BASELINES)
    dispatch_parser.add_argument("agent",
        nargs="?", default=None,
        choices=known_agents + ["auto"],
        help=f"Harness name: {', '.join(known_agents + ['auto'])}. Optional when --as-agent triggers auto-selection.")
    dispatch_parser.add_argument("--task", required=True,
        help="Task description for the harness")
    dispatch_parser.add_argument("--story", default=None, dest="story_id",
        help="Story/task ID for context labelling")
    dispatch_parser.add_argument("--create-story", action="store_true",
        help="Create the explicit --story ID if it does not exist")
    dispatch_parser.add_argument("--issue", type=int, default=None,
        help="GitHub issue number to associate this dispatch with (auto-detected from #N in --task if omitted)")
    dispatch_parser.add_argument(
        "--force-harness", "--force-agent", action="store_true", dest="force_agent",
        help="Bypass capability routing — dispatch to the exact harness specified",
    )
    dispatch_parser.add_argument(
        "--allow-reroute", action="store_true", dest="allow_reroute",
        help="Opt in to a silent local-harness reroute (e.g. to a capability fallback) "
             "instead of failing closed. Only affects agent=local dispatches.",
    )
    dispatch_parser.add_argument(
        "--override", "--force", action="store_true", dest="override_claim",
        help="Force-take or preempt active story lease for this dispatch (gh:#2511, #2528)",
    )
    dispatch_parser.add_argument("--static-baseline", action="store_true", dest="static_baseline",
        help="Bypass learned capability-score routing for this dispatch — use the "
             "deterministic static baseline pick instead (Phase 2, #914-adjacent)")
    dispatch_parser.add_argument("--pass-env", action="append", default=[], metavar="NAME",
                                 help="Pass an allowlisted environment variable to this job only (repeatable)")
    dispatch_parser.add_argument("--requires-gh-write", action="store_true", dest="requires_gh_write",
        help="Task needs gh write (PR review/merge/comment). Requires a role GitHub App token "
             "(synlynk identity init --role); fails closed if none (#569). "
             "Also hints routing to a GH-capable agent unless --force-agent (#426).")
    dispatch_parser.add_argument("--task-type", default=None, dest="task_type",
                                 help="Classify the dispatch task (for example, review) for task-specific handling")
    dispatch_parser.add_argument(
        "--local-pilot-class",
        choices=[
            "test_summary", "test_diagnosis", "codepath_summary",
            "change_summary", "documentation_edit", "mechanical_edit",
        ],
        default=None,
        help="Explicitly classify a task for the gated 20%% Local Harness pilot",
    )
    dispatch_parser.add_argument(
        "--model-tier", choices=["fast", "pro", "reasoning"], default=None,
        dest="model_tier",
        help="Model cost/capability tier; omitted selects from task intent and AST blast radius",
    )
    dispatch_parser.add_argument(
        "--model", default=None,
        help="Explicit model identifier; for local, use an exact dispatch-approved oMLX ID "
             "already present in live /v1/models inventory (no load/reload or fallback)",
    )
    dispatch_parser.add_argument(
        "--effort", choices=["low", "high"], default=None,
        help="Reasoning effort for the selected model",
    )
    dispatch_parser.add_argument("--task-domain", default=None, dest="task_domain",
                                 help="Capability domain used by adaptive EV routing")
    dispatch_parser.add_argument("--criticality", type=float, default=1.0,
                                 help="Task criticality multiplier for adaptive routing")
    dispatch_parser.add_argument(
        "--gh-write-target-kind",
        choices=["issue", "pr"],
        default=None,
        dest="gh_write_target_kind",
        help="Explicitly set the gh-write verification target kind (issue or pr). "
             "If omitted, defaults to 'pr' when --task-type review is set, else 'issue'.",
    )
    dispatch_parser.add_argument(
        "--gh-write-expect", "--expect",
        choices=["comment_posted", "review_posted", "pr_open", "merged", "closed", "created"],
        default=None,
        dest="gh_write_expect",
        help="Explicitly set expected GitHub write effect (comment_posted, review_posted, pr_open, merged, closed, created).",
    )
    dispatch_parser.add_argument(
        "--requires",
        action="append",
        default=[],
        help="Declare a required capability for this dispatch (repeatable, e.g. docker, mcp, gh-write)",
    )
    dispatch_parser.add_argument(
        "--context-mode", choices=["none", "task", "full"], default="task",
        dest="context_mode", help="Context injection mode"
    )
    dispatch_parser.add_argument(
        "--full-context", action="store_true", dest="full_context",
        help="Bypass 3k token budget ceiling and inject full uncompacted context",
    )
    dispatch_parser.add_argument(
        "--skip-preflight", action="store_true", dest="skip_preflight",
        help="Bypass harness preflight checks"
    )
    dispatch_parser.add_argument(
        "--override-wip", metavar="REASON",
        help="Bypass the dispatch PR WIP limit and audit the reason",
    )
    dispatch_parser.add_argument(
        "--dangerously-skip-permissions", "--insecure-skip-permissions", action="store_true", dest="skip_permissions",
        help="Explicitly bypass harness permission prompts (unsafe; opt-in only)",
    )
    dispatch_parser.add_argument(
        "--container-image",
        default=None,
        dest="container_image",
        help=(
            "Run this dispatch inside a container of this image. "
            "Absent means the host subprocess. There is no default image."
        ),
    )
    dispatch_parser.add_argument(
        "--base", default=None,
        help="Explicit base branch/ref to anchor the job worktree to (overrides auto-stacking)"
    )
    dispatch_parser.add_argument(
        "--dry-run", action="store_true", dest="dry_run",
        help="Print what would be dispatched (task digest, context digest) without creating a job, worktree, or cost entry (see #720)"
    )
    dispatch_parser.add_argument(
        "--grant", action="append", default=[],
        help="Add a permission for this dispatch (repeatable)"
    )
    dispatch_parser.add_argument(
        "--revoke", action="append", default=[],
        help="Remove a permission for this dispatch (repeatable)"
    )
    dispatch_parser.add_argument(
        "--scope-paths", action="append", default=[],
        dest="scope_paths",
        help="Restrict this dispatch to only touching files matching this glob (repeatable, "
             "e.g. --scope-paths 'docs/superpowers/specs/**'). Declaring this denies automatic "
             "PR creation by default unless --requires-gh-write is also set. See #769.",
    )
    dispatch_parser.add_argument(
        "--session",
        dest="session_id",
        default=None,
        help="Override the active session_id for this dispatch (defaults to .synlynk/active_session.json)",
    )
    dispatch_parser.add_argument(
        "--as-agent",
        dest="as_agent",
        default=None,
        help="Dispatch as this workspace agent (ID or role alias). Resolves GitHub identity "
             "and, if the harness positional is omitted, auto-selects a harness by role fit.",
    )
    dispatch_parser.add_argument(
        "--role",
        dest="role",
        default=None,
        help="Explicit role identity for this dispatch (e.g. qa, dev, architect). Required "
             "for --requires-gh-write dispatches that have no --as-agent or role-tagged "
             "--story to resolve a role from (#423, #569).",
    )

    jobs_parser = subparsers.add_parser("jobs", help="List dispatched background jobs")
    jobs_parser.add_argument("--all", action="store_true", dest="all_jobs",
        help="Include completed and failed jobs")
    jobs_parser.add_argument("--summary", metavar="JOB_ID")
    jobs_parser.add_argument("--json", action="store_true", dest="json_output",
        help="Output canonical job-truth projections and evidence summaries")
    jobs_parser.add_argument("--watch", action="store_true",
        help="Refresh table every 2 seconds until Ctrl-C")
    jobs_parser.add_argument("--stalled", action="store_true",
        help="List jobs awaiting handoff")
    jobs_parser.add_argument("--verify", action="store_true",
        help="Opt into live GitHub verification (spawns gh); default renders from state.db")
    jobs_sub = jobs_parser.add_subparsers(dest="jobs_cmd")
    reconcile_p = jobs_sub.add_parser("reconcile", help="Append evidence and reconcile one job through the canonical oracle")
    reconcile_p.add_argument("job_id")
    reconcile_p.add_argument("--evidence-json", default=None,
        help="JSON object describing an evidence observation; omitted requests verification")
    cleanup_resolve_p = jobs_sub.add_parser(
        "cleanup-resolve",
        help="Accept aged cleanup uncertainty and release reserved capacity",
    )
    cleanup_resolve_p.add_argument("job_id")
    cleanup_resolve_p.add_argument(
        "--accept-risk", action="store_true",
        help="Acknowledge that process termination was not independently verified",
    )
    cleanup_resolve_p.add_argument(
        "--reason", required=True,
        help="Non-empty audit reason for accepting cleanup uncertainty",
    )
    handoff_p = jobs_sub.add_parser("handoff", help="Transfer a stalled job to another harness")
    handoff_p.add_argument("job_id")
    handoff_p.add_argument("--to-harness", "--to-agent", "--to", dest="to_agent", default=None,
        help="Harness to hand off the stalled job to")
    reap_p = jobs_sub.add_parser(
        "reap",
        help="Reap dead-PID daemon_jobs stuck in status=running (dry-run default; --apply writes)",
    )
    reap_p.add_argument(
        "--apply",
        action="store_true",
        help="Actually mark zombies timed_out (default is dry-run)",
    )
    reap_p.add_argument(
        "--all-projects",
        action="store_true",
        dest="all_projects",
        help="Scan every ~/.synlynk/projects/*/state.db (default: current project only)",
    )
    jobs_sub.add_parser(
        "label-eval",
        help="Print observe-only terminal label sample, contradiction, and mismatch rate",
    )

    eval_parser = subparsers.add_parser(
        "eval", help="Continuous-eval reports (observe only; changes nothing)"
    )
    eval_sub = eval_parser.add_subparsers(dest="eval_cmd")
    eval_labels_p = eval_sub.add_parser(
        "labels",
        help="Per-label false-positive and false-negative rates over a window",
    )
    # `report` is the documented spelling (gh:#6171 Phase 1 step 3) and is
    # optional, so the shorter `synlynk eval labels` keeps working. An
    # explicit choices list keeps a typo an error rather than a silent no-op.
    eval_labels_p.add_argument(
        "eval_labels_action", nargs="?", default="report", choices=["report"],
        metavar="report",
        help="Report the rates (default, and the only action)",
    )
    eval_labels_p.add_argument(
        "--window", default="7d", choices=["7d", "28d"],
        help="Rolling window to report over (default: 7d)",
    )
    eval_labels_p.add_argument(
        "--record", action="store_true",
        help="Persist the run record (idempotent per window and day)",
    )
    eval_labels_p.add_argument(
        "--json", action="store_true", dest="json_output",
        help="Output machine-readable JSON",
    )

    eval_collect_p = eval_sub.add_parser(
        "collect",
        help="Materialize operational rows into eval_stage_event / eval_change_event",
    )
    eval_collect_p.add_argument(
        "--json", action="store_true", dest="json_output",
        help="Output machine-readable JSON",
    )

    eval_report_p = eval_sub.add_parser(
        "report",
        help="Print observe-only dwell, loop, and autonomy metrics",
    )
    eval_report_p.add_argument(
        "--story", default=None, dest="story_id",
        help="Filter report to a single story ID",
    )
    eval_report_p.add_argument(
        "--window", default="28d", choices=["7d", "28d"],
        help="Rolling window to report over (default: 28d)",
    )
    eval_report_p.add_argument(
        "--json", action="store_true", dest="json_output",
        help="Output machine-readable JSON",
    )

    eval_promo_p = eval_sub.add_parser(
        "promotion",
        help="Advisory promotion/demotion report for gates or roles (changes nothing)",
    )
    eval_promo_p.add_argument(
        "--gate", default=None,
        help="Evaluate a named policy gate (e.g. governs_authority, muse_shadow)",
    )
    eval_promo_p.add_argument(
        "--role", default=None,
        help="Evaluate a named sweep/agent role (e.g. pm, tpm, maintainer)",
    )
    eval_promo_p.add_argument(
        "--window", default=None, choices=["7d", "14d", "28d"],
        help="Optional reporting window override",
    )
    eval_promo_p.add_argument(
        "--json", action="store_true", dest="json_output",
        help="Output machine-readable JSON",
    )

    eval_health_p = eval_sub.add_parser(
        "health",
        help="Check coverage, non-zero rate, and staleness of eval metrics",
    )
    eval_health_p.add_argument(
        "--json", action="store_true", dest="json_output",
        help="Output machine-readable JSON",
    )

    relay_parser = subparsers.add_parser("relay", help="Relay event broker commands")
    relay_sub = relay_parser.add_subparsers(dest="relay_action")

    relay_start_p = relay_sub.add_parser("start", help="Start relay broker (foreground)")
    relay_start_p.add_argument("--port", type=int, default=7432,
        help="Port to listen on (default: 7432)")
    relay_start_p.add_argument("--daemon", action="store_true", help="Start in the background")
    relay_start_p.add_argument("--hub", action="store_true", help="Opt in to the configured NATS hub (foreground only)")
    relay_start_p.add_argument("--device-id", help="Device ID minted by relay device add")
    relay_start_p.add_argument("--config-dir", help="Hub credential/config directory (default: ~/.synlynk/relay)")
    relay_start_p.add_argument("--hub-url", help="Override configured NATS URL")
    relay_start_p.add_argument("--credential-file", help="Exported credential for this device only; no administrator registry required")
    relay_start_p.add_argument("--workspace-id", help="Workspace scope for --credential-file")

    relay_status_p = relay_sub.add_parser("status", help="Show relay health")
    relay_status_p.add_argument("--relay-url", default=None, dest="relay_url")
    relay_status_p.add_argument("--json", action="store_true", help="Output machine-readable JSON")

    relay_send_p = relay_sub.add_parser("send", help="Send a message to an agent")
    relay_send_p.add_argument("--to-agent", required=True, dest="to_agent")
    relay_send_p.add_argument("--message", required=True)
    relay_send_p.add_argument("--relay-url", default=None, dest="relay_url")

    relay_tail_p = relay_sub.add_parser("tail", help="Stream relay events")
    relay_tail_p.add_argument("--relay-url", default=None, dest="relay_url")

    relay_broadcast_p = relay_sub.add_parser("broadcast", help="Send a broadcast event to the relay")
    relay_broadcast_p.add_argument("body", help="Message body")
    relay_broadcast_p.add_argument("--kind", default="message",
        choices=["motd", "wellness", "message", "joke", "custom"],
        help="Broadcast kind (default: message)")
    relay_broadcast_p.add_argument("--relay-url", default=None, dest="relay_url",
        help="Relay URL (default: http://localhost:27472)")

    relay_peer_p = relay_sub.add_parser("peer", help="Manage P2P mesh relay peers")
    relay_peer_sub = relay_peer_p.add_subparsers(dest="relay_peer_action")
    relay_peer_add_p = relay_peer_sub.add_parser("add", help="Add a peer relay node")
    relay_peer_add_p.add_argument("peer_url", help="Peer relay URL (e.g. http://127.0.0.1:7433)")
    relay_peer_add_p.add_argument("--relay-url", default=None, dest="relay_url")
    relay_peer_list_p = relay_peer_sub.add_parser("list", help="List connected peer relay nodes")
    relay_peer_list_p.add_argument("--relay-url", default=None, dest="relay_url")

    relay_hub_p = relay_sub.add_parser("hub", help="Configure an opt-in hosted hub")
    relay_hub_sub = relay_hub_p.add_subparsers(dest="relay_hub_action")
    relay_hub_init_p = relay_hub_sub.add_parser("init", help="Generate private NATS config with JetStream and authentication")
    relay_hub_init_p.add_argument("--listen", default="127.0.0.1:4222", help="NATS server bind address (default: 127.0.0.1:4222)")
    relay_hub_init_p.add_argument("--url", default="nats://127.0.0.1:4222", help="NATS URL used by this device")
    relay_hub_connect_p = relay_hub_sub.add_parser("connect", help="Connect workspace to a managed NATS hub")
    relay_hub_connect_p.add_argument("token", help="Managed workspace token")
    relay_hub_connect_p.add_argument("--url", default=None, help="Managed service URL (e.g. https://relay.synlynk.com)")
    relay_hub_connect_p.add_argument("--probe", action="store_true", help="Perform preflight handshake probe")
    relay_device_p = relay_sub.add_parser("device", help="Manage self-hosted credentials; server reload required after changes")
    relay_device_sub = relay_device_p.add_subparsers(dest="relay_device_action")
    relay_device_add_p = relay_device_sub.add_parser("add", help="Mint a device and regenerate server authorization")
    relay_device_add_p.add_argument("name")
    relay_device_revoke_p = relay_device_sub.add_parser("revoke", help="Revoke locally; reload NATS to revoke live access")
    relay_device_revoke_p.add_argument("device_id")
    for command_parser in (relay_hub_init_p, relay_hub_connect_p, relay_device_add_p, relay_device_revoke_p):
        command_parser.add_argument("--workspace-id", required=True)
        command_parser.add_argument("--config-dir", default=None, help="Private config directory (default: ~/.synlynk/relay)")
    for name in ("subscribe", "unsubscribe"):
        command_parser = relay_sub.add_parser(name, help="Select inbound hub delivery; restart bridge to apply")
        command_parser.add_argument("pattern", help="Relative NATS pattern, e.g. 'job.>' or 'sentinel.*'; missing file = all, empty list = none; excluded events are skipped")

    logs_parser = subparsers.add_parser("logs", help="Tail the output log of a job")
    logs_parser.add_argument("--job", required=True, dest="job_id",
        help="Job ID (from `synlynk jobs`)")
    logs_parser.add_argument("--tail", type=int, default=50,
        help="Number of lines to show (default: 50)")

    subparsers.add_parser(
        "backfill-capability-ratings",
        help="Resolve/create story_ids for completed jobs missing one and write their capability ratings",
    )

    shadow_review_parser = subparsers.add_parser(
        "shadow-review",
        help="Record and report non-binding shadow reviews (muse)",
    )
    shadow_review_sub = shadow_review_parser.add_subparsers(dest="shadow_review_action")
    shadow_run_parser = shadow_review_sub.add_parser(
        "run", help="Dispatch a muse shadow-review job for a PR")
    shadow_run_parser.add_argument("pr", type=int, help="PR number to shadow-review")
    shadow_run_parser.add_argument("--force-harness", choices=["muse"])
    shadow_run_parser.add_argument("--job-estimate", type=float, default=1.0,
        help="Estimated job cost in USD (default: 1.0)")
    shadow_resolve_parser = shadow_review_sub.add_parser(
        "resolve", help="Fill shadow rows for a PR with the binding verdict")
    shadow_resolve_parser.add_argument("pr", type=int, help="PR number to resolve")
    shadow_resolve_parser.add_argument("--verdict", default=None,
        help="Binding verdict (APPROVE or REQUEST_CHANGES); required, read it via `synlynk gh --role qa -- pr view`")
    shadow_resolve_parser.add_argument("--reviewer", default=None,
        help="Binding reviewer harness; required")
    shadow_resolve_parser.add_argument("--head-sha", default=None,
        help="Commit the binding verdict reviewed (>=7 chars); required, only matching shadow rows resolve")
    shadow_review_sub.add_parser(
        "report", help="Print the shadow-review upgrade decision")

    shell_parser = subparsers.add_parser(
        "shell", help="Spawn a subshell with synlynk context injected")
    shell_parser.add_argument("--story", default=None, dest="story_id",
        help="Story ID to label the shell session")

    open_parser = subparsers.add_parser(
        "open", help="Open a harness CLI interactively with pre-loaded context")
    open_parser.add_argument(
        "agent",
        choices=sorted(CORE_FLEET),
        help=(
            f"Agent name: {', '.join(sorted(CORE_FLEET))} "
            "(local is experimental — use dispatch, not open)"
        ),
    )
    open_parser.add_argument("--story", default=None, dest="story_id",
        help="Story ID for context labelling")

    launch_parser = subparsers.add_parser(
        "launch",
        help=(
            "Pick your first task and dispatch it (FTUE task picker); "
            "approved plans run unattended via `synlynk run --milestone`"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="\n".join([
            "Capabilities:",
            *format_capability_introductions(),
        ]),
    )
    launch_parser.add_argument("--dry-run", action="store_true", dest="dry_run",
        help="Print selected tasks without TUI or dispatching")
    launch_parser.add_argument("--list", action="store_true", dest="list_mode",
        help="Print full template pool with trigger conditions")

    run_parser = subparsers.add_parser(
        "run",
        help=(
            "Run approved plans unattended via `synlynk run --milestone`; "
            "ad-hoc dispatch is the exception"
        ),
    )
    run_parser.add_argument(
        "--milestone",
        default=None,
        help="Target milestone (approved-plan execution is unattended by default)",
    )
    run_parser.add_argument("--unattended", "--autonomous", action="store_true", dest="unattended",
                            help="Execute milestone DAG unattended without turn-taking approvals")
    run_parser.add_argument("--dag", action="store_true", dest="dag_view",
                            help="Render launch DAG and status without executing")
    run_parser.add_argument("--dry-run", action="store_true", dest="dry_run",
                            help="Simulate execution without modifying state")
    run_parser.add_argument("--max-parallel", type=int, default=4, dest="max_parallel",
                            help="Maximum parallel independent tasks")
    run_sub = run_parser.add_subparsers(dest="run_action")
    trio_parser = run_sub.add_parser("--trio",
        help="Dispatch all functional agents in parallel (not the sequential Trio pipeline)")
    trio_parser.add_argument("--task", required=True,
        help="Task description sent to all agents")
    trio_parser.add_argument("--story", default=None, dest="story_id",
        help="Story ID for context labelling")

    story_parser = subparsers.add_parser("story", help="Manage stories")
    story_sub = story_parser.add_subparsers(dest="story_action")
    story_create_parser = story_sub.add_parser("create", help="Create a story")
    story_create_parser.add_argument("--title", required=True)
    story_create_parser.add_argument("--engg", default=None, dest="engg_domain")
    story_create_parser.add_argument("--discipline", default=None)
    story_create_parser.add_argument("--org", default=None, dest="org_domain")
    story_create_parser.add_argument("--role", default=None)
    story_create_parser.add_argument("--stage", default=None)
    story_create_parser.add_argument("--phase", default="build")
    story_create_parser.add_argument("--org-tags", nargs="*", default=[],
                                      dest="org_domain_tags",
                                      help="Secondary org domain tags (Tokq discoverability only)")
    story_create_parser.add_argument(
        "--tokens", type=int, default=None, dest="estimated_tokens",
        help="Estimated token budget (set by AI planner)"
    )
    story_create_parser.add_argument(
        "--stack-tags", nargs="*", default=None, dest="stack_tags",
        help="Workspace stack tags; auto-detected when omitted"
    )
    story_create_parser.add_argument(
        "--override", action="store_true", default=False,
        help="Allow attaching to a terminal (done/shipped/archived/cancelled) goal"
    )
    story_sub.add_parser("list", help="List all stories")
    story_ready_parser = story_sub.add_parser("ready", help="Mark a story ready for scheduling")
    story_ready_parser.add_argument("story_id", nargs="?", default=None)
    story_ready_parser.add_argument("--all", action="store_true", dest="all_stories",
                                     help="Mark every draft story ready")
    story_draft_parser = story_sub.add_parser("draft", help="Revert a story to draft")
    story_draft_parser.add_argument("story_id")
    story_done_parser = story_sub.add_parser("done", help="Mark a story done")
    story_done_parser.add_argument("story_id")
    story_reclaim_parser = story_sub.add_parser("reclaim", help="Reclaim orphaned in_progress stories")
    story_reclaim_parser.add_argument("--max-age", type=int, default=30, help="Maximum age in minutes (default: 30)")
    story_reclaim_parser.add_argument("--dry-run", action="store_true", help="Print stranded stories without modifying")
    story_claim_parser = story_sub.add_parser("claim", help="Take an interactive home claim on a story (gh:#2511)")
    story_claim_parser.add_argument("story_id")
    story_claim_parser.add_argument("--harness", default=None, help="Harness identity; auto-detected if omitted")
    story_claim_parser.add_argument("--duration", type=int, default=2700, help="Claim TTL in seconds (default: 45min)")
    story_claim_parser.add_argument("--override", action="store_true", help="Force-take the claim even if another live session holds it")
    story_update_parser = story_sub.add_parser("update", help="Update a story's status, stage, or attributes (gh:#2511, #2528)")
    story_update_parser.add_argument("story_id")
    story_update_parser.add_argument("--status", choices=["draft", "ready", "in_progress", "done"], default=None, help="Update story status")
    story_update_parser.add_argument("--stage", default=None, help="Update GOVERNS stage")
    story_update_parser.add_argument("--title", default=None, help="Update story title")
    story_update_parser.add_argument("--role", default=None, help="Update story role")
    story_update_parser.add_argument("--phase", default=None, help="Update story phase")
    story_update_parser.add_argument("--umbrella", action="store_true", default=None, dest="umbrella", help="Mark as umbrella story")
    story_update_parser.add_argument("--no-umbrella", action="store_false", dest="umbrella", help="Clear umbrella story flag")
    story_update_parser.add_argument("--harness", default=None, help="Harness identity; auto-detected if omitted")
    story_update_parser.add_argument("--override", action="store_true", help="Force-take claim if transitioning to in_progress")

    story_depend_parser = story_sub.add_parser("depend", help="Record a story dependency (gh:#5525)")
    story_depend_parser.add_argument("story_id")
    story_depend_parser.add_argument("--on", required=True, dest="depends_on_story_id", help="Story ID this story depends on")

    story_reconcile_parser = story_sub.add_parser(
        "reconcile",
        help="Reconcile in-progress stories against job, branch, claim, and PR evidence",
    )
    story_reconcile_parser.add_argument(
        "--apply",
        action="store_true",
        default=False,
        help="Apply verified transitions (default is report-only)",
    )

    story_sub.add_parser("sync", help="Sync/render todo.md from state.db")

    pm_parser = subparsers.add_parser("pm", help="PM agent commands")
    pm_subparsers = pm_parser.add_subparsers(dest="pm_command")
    pm_sweep_parser = pm_subparsers.add_parser(
        "sweep", help="Run one competitive-intelligence sweep pass"
    )
    pm_sweep_parser.add_argument(
        "--dry-run", action="store_true",
        help="Print the composed research prompt without invoking Claude"
    )
    pm_sweep_parser.add_argument(
        "--radar", action="store_true",
        help="Plot Ring 3 opportunities to .synlynk/radar.json and docs/pm/opportunities-radar.md"
    )
    pm_sweep_parser.add_argument("--story", help="Story ID to check for an active claim")
    pm_sweep_parser.add_argument(
        "--estimate-usd", type=float,
        help="Estimated sweep cost in USD (defaults to the guard's per-job cap)",
    )
    pm_subparsers.add_parser("wake", help="Approve/reprioritize TPM's drafted intake queue (durable wake cycle)")

    tpm_parser = subparsers.add_parser("tpm", help="TPM sweep commands")
    tpm_subparsers = tpm_parser.add_subparsers(dest="tpm_command")
    sweep_parser = tpm_subparsers.add_parser(
        "sweep", help="Run one autonomous sweep pass over ready stories"
    )
    sweep_parser.add_argument("--assignee", default="nikhilsoman")
    sweep_modes = sweep_parser.add_mutually_exclusive_group()
    sweep_modes.add_argument(
        "--patch-slot", nargs="+", type=int, metavar="ISSUE",
        help="Preview a patch slot for the supplied Maintainer combined ticket numbers",
    )
    sweep_modes.add_argument(
        "--archive-stories", nargs="+", metavar="STORY_ID",
        help="Archive only the supplied stories instead of running a sweep pass",
    )
    sweep_parser.add_argument(
        "--dry-run", action="store_true", help="Preview --archive-stories without writing",
    )
    sweep_parser.add_argument(
        "--observe-patch-slot", action="store_true",
        help="Report the patch slot in observe mode (requires --patch-slot)",
    )
    tpm_subparsers.add_parser("wake", help="Raw GitHub-issue intake, triage, ambiguity routing (durable wake cycle)")

    score_parser = subparsers.add_parser("score", help="Manage capability scores")
    score_sub = score_parser.add_subparsers(dest="score_action")
    score_add_parser = score_sub.add_parser("add", help="Add a human quality rating")
    score_add_parser.add_argument("story_id")
    score_add_parser.add_argument("rating", type=float)
    score_add_parser.add_argument("--note", default=None)
    score_add_parser.add_argument("--rework", action="store_true")
    score_list_parser = score_sub.add_parser("list", help="Show capability scores")
    score_list_parser.add_argument("--engg", default=None)
    score_list_parser.add_argument("--org", default=None)
    score_list_parser.add_argument("--industry", default=None)
    charters_parser = subparsers.add_parser("charters", help="Manage living role charters")
    charters_sub = charters_parser.add_subparsers(dest="charters_action")
    charters_adapt_parser = charters_sub.add_parser("adapt", help="Detect empirical charter drift")
    charters_adapt_parser.add_argument("--threshold", type=float, default=0.25)
    charters_adapt_parser.add_argument("--write-proposals", action="store_true",
                                       help="Write reviewable proposal files")
    charter_parser = subparsers.add_parser("charter", help="Migrate/validate individual role charters (Charter v3.0)")
    charter_sub = charter_parser.add_subparsers(dest="charter_action")
    charter_migrate_parser = charter_sub.add_parser("migrate", help="Migrate a v1/v2.0 charter to Charter v3.0")
    charter_migrate_parser.add_argument("--role", required=True, help="Role to migrate (e.g. pm, dev)")
    charter_migrate_parser.add_argument("--apply", action="store_true", help="Write the migrated v3 YAML file (default: dry-run)")
    attest_parser = score_sub.add_parser("attest", help="Retroactively attest model version")
    attest_parser.add_argument("story_id")
    attest_parser.add_argument("--model", required=True)

    cost_parser = subparsers.add_parser("cost", help="Manage the cost ledger")
    cost_sub = cost_parser.add_subparsers(dest="cost_action")
    cost_log_parser = cost_sub.add_parser("log", help="Log a manual cost entry for native/unwrapped sessions")
    cost_log_parser.add_argument("--harness", "--agent", required=True, dest="harness")
    cost_log_parser.add_argument("--tokens-in", type=int, required=True, dest="tokens_in")
    cost_log_parser.add_argument("--tokens-out", type=int, required=True, dest="tokens_out")
    cost_log_parser.add_argument("--story-id", "--story", default=None, dest="story_id")
    cost_log_parser.add_argument("--task-type", default=None, dest="task_type")
    cost_log_parser.add_argument("--job-id", default=None, dest="job_id")
    cost_log_parser.add_argument(
        "--pr", type=int, default=None,
        help="PR number for native/interactive implementation or review provenance",
    )
    cost_log_parser.add_argument("--model", default=None,
        help="Exact model identifier for this native/interactive session")
    cost_log_parser.add_argument(
        "--role",
        default=None,
        help="Workspace role for this native session (qa tags reviewer provenance)",
    )
    cost_log_parser.add_argument("--note", default=None)
    cost_true_up_parser = cost_sub.add_parser("true-up", help="Reconcile subscription costs for a month")
    cost_true_up_parser.add_argument("--month", default=None, help="Billing month in YYYY-MM format")
    cost_true_up_parser.add_argument("--harness", default=None)
    cost_sub.add_parser("billing", help="Show harness subscription billing and amortization configuration")
    cost_audit_parser = cost_sub.add_parser("audit", help="Reconcile and report cost evidence by job decision revision")
    cost_audit_sub = cost_audit_parser.add_subparsers(dest="cost_audit_action")
    cost_audit_sub.add_parser("reconcile", help="Consume terminal decisions and snapshot legacy cost rows")
    cost_audit_import_parser = cost_audit_sub.add_parser("import", help="Import a provider billing JSONL/JSON/CSV export")
    cost_audit_import_parser.add_argument("--path", required=True, help="Provider export file")
    cost_audit_import_parser.add_argument("--provider", required=True, help="Provider name recorded with source facts")
    cost_audit_import_parser.add_argument("--account", default="", help="Provider account or billing workspace identifier")
    cost_audit_correct_parser = cost_audit_sub.add_parser("correct", help="Preview or append a source correction")
    cost_audit_correct_parser.add_argument("--source-kind", required=True)
    cost_audit_correct_parser.add_argument("--account", default="")
    cost_audit_correct_parser.add_argument("--record-id", required=True)
    cost_audit_correct_parser.add_argument("--replacement", required=True, help="JSON file containing replacement source fields")
    cost_audit_correct_parser.add_argument("--reason", required=True)
    cost_audit_correct_parser.add_argument("--apply", action="store_true", help="Append the correction; omit to preview")
    cost_audit_sub.add_parser("report", help="Print the read-only cost audit report as JSON")
    cost_audit_repair = cost_audit_sub.add_parser("repair-muse", help="Preview or repair Muse models and estimated costs")
    cost_audit_repair.add_argument("--apply", action="store_true", help="Apply the repair; omit to preview")

    reprice = cost_sub.add_parser("reprice", help="Price unpriced transcript-derived cost entries")
    reprice.add_argument("--dry-run", action="store_true", help="Preview changes without writing")
    cost_session = cost_sub.add_parser("session", help="Show captured API-equivalent session cost")
    cost_session.add_argument("--session", dest="session_id", help="Captured session ID (default: newest capture)")
    cap = cost_sub.add_parser("capture-session", help="Capture a native Claude session's usage from its transcript")
    cap.add_argument("--session", dest="session_id")
    cap.add_argument("--transcript")
    cap.add_argument("--pending", action="store_true", help="Sweep all pending native transcripts")
    cap.add_argument("--projects-dir", default=None)
    cap.add_argument("--final", action="store_true")
    link = cost_sub.add_parser("link-session", help="Link a captured session to a PR")
    link.add_argument("--session", required=True, dest="session_id")
    link.add_argument("--pr", type=int, required=True)
    link.add_argument("--role", choices=["implementer", "reviewer"], default="implementer")
    backfill_cmd = cost_sub.add_parser("backfill-native", help="Backfill native sessions replacing estimated_manual rows with transcripts")
    backfill_cmd.add_argument("--apply", action="store_true", help="Apply backfill changes (default: dry-run)")

    epic_parser = subparsers.add_parser("epic", help="Manage epic integration branches")
    epic_sub = epic_parser.add_subparsers(dest="epic_action")
    epic_open_parser = epic_sub.add_parser(
        "open", help="Create epic/<name> from origin/main if it does not exist"
    )
    epic_open_parser.add_argument("name")
    epic_rollup_parser = epic_sub.add_parser(
        "rollup", help="Print the gh pr create arguments for the epic roll-up PR (no network write)"
    )
    epic_rollup_parser.add_argument("name")

    features_parser = subparsers.add_parser("features", help="Print a read-only Markdown feature checklist")
    features_parser.add_argument("--out", metavar="FILE", help="Write the checklist to a file")
    roadmap_parser = subparsers.add_parser("roadmap", help="Manage the roadmap")
    roadmap_sub = roadmap_parser.add_subparsers(dest="roadmap_action")
    roadmap_drop_parser = roadmap_sub.add_parser("drop", help="Drop a roadmap arc")
    roadmap_drop_parser.add_argument("--arc", required=True)
    roadmap_drop_parser.add_argument("--reason", required=True)
    roadmap_drop_parser.add_argument("--dry-run", action="store_true")
    roadmap_drop_parser.add_argument("--role", default="pm")
    roadmap_add_parser = roadmap_sub.add_parser("add", help="Add or update a roadmap arc or phase")
    roadmap_add_parser.add_argument("--version", required=True)
    roadmap_add_parser.add_argument("--title", default=None)
    roadmap_add_parser.add_argument("--status", default=None)
    roadmap_add_parser.add_argument("--target-date", default=None, dest="target_date")
    roadmap_add_parser.add_argument("--release-anchor", default=None, dest="release_anchor")
    roadmap_add_parser.add_argument("--notes", default=None)
    roadmap_add_parser.add_argument("--phase-title", default=None, dest="phase_title")
    roadmap_add_parser.add_argument("--priority", default=None)
    roadmap_add_parser.add_argument("--story-id", default=None, dest="story_id")
    roadmap_add_parser.add_argument("--goal-id", default=None, dest="goal_id")
    roadmap_add_parser.add_argument("--role", default="pm")

    roadmap_update_parser = roadmap_sub.add_parser("update", help="Update a roadmap phase")
    roadmap_update_parser.add_argument("--phase-id", type=int, default=None, dest="phase_id")
    roadmap_update_parser.add_argument("--arc", default=None)
    roadmap_update_parser.add_argument("--phase-title", default=None, dest="phase_title")
    roadmap_update_parser.add_argument("--target-arc", default=None, dest="target_arc")
    roadmap_update_parser.add_argument("--release-anchor", default=None, dest="release_anchor")
    roadmap_update_parser.add_argument("--title", default=None)
    roadmap_update_parser.add_argument("--status", default=None)
    roadmap_update_parser.add_argument("--priority", default=None)
    roadmap_update_parser.add_argument("--story-id", default=None, dest="story_id")
    roadmap_update_parser.add_argument("--notes", default=None)
    roadmap_update_parser.add_argument("--role", default="pm")

    roadmap_reassign_parser = roadmap_sub.add_parser("reassign", help="Reassign a roadmap phase to another arc")
    roadmap_reassign_parser.add_argument("--phase-id", type=int, default=None, dest="phase_id")
    roadmap_reassign_parser.add_argument("--arc", default=None)
    roadmap_reassign_parser.add_argument("--phase-title", default=None, dest="phase_title")
    roadmap_reassign_parser.add_argument("--target-arc", required=True, dest="target_arc")
    roadmap_reassign_parser.add_argument("--goal-id", default=None, dest="goal_id")
    roadmap_reassign_parser.add_argument("--reason", default=None)
    roadmap_reassign_parser.add_argument("--release-anchor", default=None, dest="release_anchor")
    roadmap_reassign_parser.add_argument("--title", default=None)
    roadmap_reassign_parser.add_argument("--status", default=None)
    roadmap_reassign_parser.add_argument("--priority", default=None)
    roadmap_reassign_parser.add_argument("--story-id", default=None, dest="story_id")
    roadmap_reassign_parser.add_argument("--notes", default=None)
    roadmap_reassign_parser.add_argument("--role", default="pm")
    roadmap_render_parser = roadmap_sub.add_parser("render", help="Render roadmap.md from state.db")
    roadmap_render_parser.add_argument("--role", default="pm")
    roadmap_sub.add_parser(
        "check", help="Report decision<->goal<->roadmap-arc drift"
    )

    proposal_parser = subparsers.add_parser(
        "proposal", help="Act on packaged release proposals (Proposal Studio gestures)"
    )
    proposal_sub = proposal_parser.add_subparsers(dest="proposal_action")
    proposal_list_parser = proposal_sub.add_parser("list", help="List open and held release proposals")
    proposal_list_parser.add_argument("--json", action="store_true", help="Emit the studio payload as JSON")
    proposal_approve_parser = proposal_sub.add_parser(
        "approve", help="Approve a proposal ticket (not a release cut)"
    )
    proposal_approve_parser.add_argument("--ticket-id", type=int, required=True, dest="ticket_id")
    proposal_hold_parser = proposal_sub.add_parser("hold", help="Hold a proposal ticket")
    proposal_hold_parser.add_argument("--ticket-id", type=int, required=True, dest="ticket_id")
    proposal_revise_parser = proposal_sub.add_parser("revise", help="Return revision instructions for a ticket")
    proposal_revise_parser.add_argument("--ticket-id", type=int, required=True, dest="ticket_id")
    proposal_revise_parser.add_argument("--instructions", required=True)
    proposal_drop_parser = proposal_sub.add_parser("drop", help="Drop a story out of the proposal pool")
    proposal_drop_parser.add_argument("--story-id", required=True, dest="story_id")
    proposal_reorder_parser = proposal_sub.add_parser("reorder", help="Reorder a ticket's constituent stories")
    proposal_reorder_parser.add_argument("--ticket-id", type=int, required=True, dest="ticket_id")
    proposal_reorder_parser.add_argument(
        "--story-id", action="append", default=[], dest="ordered_story_ids",
        help="Story id in target order; repeat once per story",
    )
    proposal_pin_parser = proposal_sub.add_parser("pin", help="Pin a story into a ticket")
    proposal_pin_parser.add_argument("--ticket-id", type=int, required=True, dest="ticket_id")
    proposal_pin_parser.add_argument("--story-id", required=True, dest="story_id")
    for _proposal_subparser in (
        proposal_list_parser, proposal_approve_parser, proposal_hold_parser, proposal_revise_parser,
        proposal_drop_parser, proposal_reorder_parser, proposal_pin_parser,
    ):
        _proposal_subparser.add_argument(
            "--role", default="pm", help="Role identity performing the gesture (gated by policy.json)"
        )
        # The CLI path carries no invocation-origin concept at all, so there is
        # no --origin flag to add here. Companion is a separate, in-process,
        # read-only surface (see companion_proposal_view below), not a mode of
        # this CLI entrypoint.
    for _proposal_subparser in (
        proposal_approve_parser, proposal_hold_parser, proposal_revise_parser,
        proposal_drop_parser, proposal_reorder_parser, proposal_pin_parser,
    ):
        _proposal_subparser.add_argument("--json", action="store_true", help="Emit the receipt as JSON")

    edition_parser = subparsers.add_parser("edition", help="View or manage Synlynk edition and hosted capabilities")
    edition_sub = edition_parser.add_subparsers(dest="edition_action")
    edition_sub.add_parser("show", help="Show current edition and enabled hosted capabilities")
    edition_set_parser = edition_sub.add_parser("set", help="Set the Synlynk edition tier")
    edition_set_parser.add_argument("tier", help="Edition tier to set (personal, team, enterprise)")

    ibpd_parser = subparsers.add_parser("ibpd", help="Intent-Based Product Development (Master Roadmap Phase 3)")
    ibpd_sub = ibpd_parser.add_subparsers(dest="ibpd_action")
    ibpd_status_p = ibpd_sub.add_parser("status", help="Show workspace IBPD delivery ladder and governance status")
    ibpd_status_p.add_argument("--json", action="store_true", help="Output machine-readable JSON")
    ibpd_tiers_p = ibpd_sub.add_parser("tiers", help="List Master Roadmap Phase 3 self-serve delivery tiers")
    ibpd_tiers_p.add_argument("--json", action="store_true", help="Output machine-readable JSON")
    ibpd_quote_p = ibpd_sub.add_parser("quote", help="Evaluate an engagement quote for a delivery tier")
    ibpd_quote_p.add_argument("--tier", type=int, default=1, help="Delivery tier id (1, 2, or 3)")
    ibpd_quote_p.add_argument("--repo", default=".", help="Target repository path")
    ibpd_quote_p.add_argument("--stories", type=int, default=1, help="Estimated story count")
    ibpd_quote_p.add_argument("--json", action="store_true", help="Output machine-readable JSON")

    policy_parser = subparsers.add_parser("policy", help="Check policy authority")
    policy_subparsers = policy_parser.add_subparsers(dest="policy_command")
    policy_subparsers.add_parser("show", help="Show the resolved policy")
    policy_check_merge_parser = policy_subparsers.add_parser(
        "check-merge", help="Check merge authority for a role per policy.json"
    )
    policy_check_merge_parser.add_argument(
        "--role", required=True, help="Role identity attempting to merge"
    )
    policy_sync_bp_parser = policy_subparsers.add_parser("sync-branch-protection", help="Configure GitHub branch protection from policy.json")
    policy_sync_bp_parser.add_argument("--dry-run", action="store_true")
    policy_subparsers.add_parser("gate-status", help="Show observe-mode gate streaks and the re-harden threshold")

    credit_parser = subparsers.add_parser("credit", help="Credit grant ledger commands")
    credit_sub = credit_parser.add_subparsers(dest="credit_action")
    grant_parser = credit_sub.add_parser("grant", help="Record a credit grant for a harness")
    grant_parser.add_argument(
        "--harness", "--agent", required=True, dest="harness",
        help="Harness name (e.g. agy, codex) (--agent is deprecated, use --harness)",
    )
    grant_parser.add_argument("--amount", type=float, required=True, help="Face-value USD amount granted")
    grant_parser.add_argument("--expires", default=None, help="ISO8601 expiry date, optional")
    grant_parser.add_argument("--note", default=None, help="Free-text note")

    backlog_parser = subparsers.add_parser("backlog", help="GOVERNS backlog automation commands")
    backlog_sub = backlog_parser.add_subparsers(dest="backlog_action")
    backlog_capture_parser = backlog_sub.add_parser("capture", help="Stage newly discovered work into backlog")
    backlog_capture_parser.add_argument("--title", required=True, help="Title of discovered work")
    backlog_capture_parser.add_argument("--description", default="", help="Detailed description")
    backlog_capture_parser.add_argument("--role", default="dev", help="Assigned role (dev, qa, pm, etc.)")
    backlog_capture_parser.add_argument("--stage", default="open", help="GOVERNS stage (open, sustain, etc.)")
    backlog_capture_parser.add_argument("--source-type", default="manual", dest="source_type")
    backlog_capture_parser.add_argument("--source-ref", default="", dest="source_ref")
    backlog_capture_parser.add_argument("--priority", type=int, default=5)
    backlog_capture_parser.add_argument("--sync-gh", action="store_true", dest="sync_gh")
    backlog_capture_parser.add_argument("--parent", type=int, default=None, dest="parent_issue")

    backlog_list_parser = backlog_sub.add_parser("list", help="List staged and discovered backlog items")
    backlog_list_parser.add_argument("--stage", default=None, help="Filter by GOVERNS stage")
    backlog_list_parser.add_argument("--unfiled", action="store_true", help="Only show unfiled items (no gh_issue)")

    backlog_sync_parser = backlog_sub.add_parser("sync", help="Synchronize staged backlog items to GitHub issues")
    backlog_sync_parser.add_argument("--dry-run", action="store_true", help="Dry run without creating real issues")
    backlog_sync_parser.add_argument("--parent", type=int, default=None, dest="parent_issue")
    backlog_sync_parser.add_argument("--stage", default=None, help="Filter by GOVERNS stage")

    backlog_ingest_parser = backlog_sub.add_parser("ingest", help="Ingest open GitHub issues into backlog")
    backlog_ingest_parser.add_argument("--sync-github", "--sync-gh", action="store_true", dest="sync_github", help="Sync/link GitHub issues during ingest")
    backlog_ingest_parser.add_argument("--limit", type=int, default=100, help="Maximum issues to fetch")

    backlog_triage_parser = backlog_sub.add_parser("triage", help="Triage staged backlog items into structured stories")
    backlog_triage_parser.add_argument("--auto-promote", action="store_true", dest="auto_promote", help="Auto-promote triaged items to ready stories")

    backlog_autopromote_parser = backlog_sub.add_parser("auto-promote", help="Promote triaged backlog items to ready state.db stories")
    backlog_autopromote_parser.add_argument("--min-tier", type=int, default=1, dest="min_tier", help="Minimum complexity tier to promote")

    quota_parser = subparsers.add_parser(
        "quota",
        help="Show per-harness quota headroom / reset windows (5h, hourly, daily, weekly, monthly)",
    )
    quota_parser.add_argument(
        "--harness", "--agent",
        default=None,
        dest="harness",
        help="Filter to a single harness (claude, agy, codex, grok, local) (--agent is deprecated, use --harness)",
    )
    quota_parser.add_argument(
        "--json",
        action="store_true",
        dest="json_output",
        help="Emit machine-readable JSON",
    )
    quota_parser.add_argument(
        "--tpm-view",
        action="store_true",
        dest="tpm_view",
        help="Show open reservations across all harnesses (read-only TPM hook view)",
    )
    quota_sub = quota_parser.add_subparsers(dest="quota_action")
    advisory_parser = quota_sub.add_parser(
        "advisory", help="Show 24H fleet utilization and dynamic surge/off-peak advisory"
    )
    advisory_parser.add_argument(
        "--json",
        action="store_true",
        dest="json_output",
        help="Emit machine-readable JSON",
    )
    calibrate_parser = quota_sub.add_parser(
        "calibrate", help="Calibrate quota ceilings from delta /usage CLI percentages"
    )
    calibrate_parser.add_argument(
        "--harness",
        required=True,
        dest="harness",
        help="Harness name (claude, agy, codex, grok)",
    )
    calibrate_parser.add_argument(
        "--window",
        default="5h",
        dest="window",
        choices=["5h", "hourly", "daily", "weekly", "monthly"],
        help="Quota window (default: 5h)",
    )
    calibrate_parser.add_argument(
        "--p1",
        type=float,
        required=True,
        dest="p1",
        help="Initial reported percentage (e.g. 10.0)",
    )
    calibrate_parser.add_argument(
        "--p2",
        type=float,
        required=True,
        dest="p2",
        help="Final reported percentage (e.g. 30.0)",
    )
    calibrate_parser.add_argument(
        "--tokens",
        type=int,
        required=True,
        dest="tokens",
        help="Executed tokens delta between p1 and p2",
    )
    calibrate_parser.add_argument(
        "--track",
        default="default",
        dest="track",
        help="Quota track (default, gemini, claude_proxy, gpt_oss)",
    )
    calibrate_parser.add_argument(
        "--json",
        action="store_true",
        dest="json_output",
        help="Emit machine-readable JSON",
    )
    federated_parser = quota_sub.add_parser(
        "federated",
        help="Show the latest subscription-quota percent per harness and window, plus 7-day dollar burn",
    )
    federated_parser.add_argument(
        "--json",
        action="store_true",
        dest="json_output",
        help="Emit machine-readable JSON",
    )

    schedule_parser = subparsers.add_parser(
        "schedule", help="Batch-assign ready stories to agents (dry-run by default)"
    )
    schedule_parser.add_argument("--execute", action="store_true",
                                  help="Enqueue and dispatch the plan instead of a dry run")
    schedule_parser.add_argument("--max-stories", type=int, default=None, dest="max_stories",
                                  help="Cap how many stories to schedule this run")

    pr_parser = subparsers.add_parser("pr", help="PR workflow commands")
    pr_sub = pr_parser.add_subparsers(dest="pr_action")
    pr_check_parser = pr_sub.add_parser("check", help="Block PR if model versions are unattested")
    pr_check_parser.add_argument(
        "--pr",
        type=int,
        dest="pr_number",
        default=None,
        help="PR number (dispatch job branches cannot auto-detect via gh pr view)",
    )
    pr_check_parser.add_argument(
        "--impact-attested",
        action="store_true",
        dest="impact_attested",
        default=False,
        help="Verify all modified symbols in PR have associated test coverage via knowledge graph",
    )
    pr_merge_parser = pr_sub.add_parser("merge", help="Squash-merge a reviewed PR as QA")
    pr_merge_parser.add_argument("pr_number", type=int)
    pr_merge_parser.add_argument("--head-sha", required=True)
    pr_sub.add_parser("gate-status", help="qa block-only merge gate (CI matrix + sentinel health)")
    pr_stale_parser = pr_sub.add_parser("stale", help="Sweep idle pull requests using the workspace stale mode")
    pr_stale_parser.add_argument("--dry-run", action="store_true", help="Record proposed actions without GitHub writes")

    provenance_parser = subparsers.add_parser("provenance", help="Attest legacy job provenance")
    provenance_sub = provenance_parser.add_subparsers(dest="provenance_action")
    provenance_attest = provenance_sub.add_parser(
        "attest", help="Record a human attestation for incomplete legacy job provenance"
    )
    provenance_attest.add_argument("job_id")
    provenance_attest.add_argument("--role", required=True)
    provenance_attest.add_argument("--task-type", required=True, dest="task_type")
    provenance_attest.add_argument("--reason", required=True)
    provenance_attest.add_argument(
        "--confirm", required=True,
        help="Exact confirmation in the form JOB_ID:ROLE:TASK_TYPE after reviewing the displayed job",
    )

    capability_parser = subparsers.add_parser("capability", help="Capability ledger commands")
    capability_sub = capability_parser.add_subparsers(dest="capability_action")
    sweep_parser = capability_sub.add_parser(
        "sweep",
        help="Run a calibration sweep across agents/models to seed the capability baseline",
    )
    regen_parser = capability_sub.add_parser(
        "regen", help="Regenerate capability policy fields from canonical state.db"
    )
    regen_parser.add_argument("--dry-run", action="store_true", dest="dry_run")
    sweep_parser.add_argument(
        "--cost-cap",
        type=float,
        default=None,
        dest="cost_cap",
        help="Override the configured cost cap (USD) for this sweep run",
    )
    sweep_parser.add_argument(
        "--harness", "--agent",
        default=None,
        dest="harness",
        help="Run calibration sweep only for the specified harness (e.g. codex, claude, agy)",
    )
    sweep_parser.add_argument("--story", required=True, help="GOVERNS-linked story for sweep dispatches")

    report_parser = capability_sub.add_parser(
        "report",
        help=(
            "Generate a task_allocation routing proposal from capability_ratings/cost_entries. "
            "pr_review_cycles is a review-round count and is not filtered by quality_verified; "
            "quality_verified filtering applies only to quality-score metrics."
        ),
    )
    report_parser.add_argument(
        "--json",
        action="store_true",
        dest="as_json",
        help="Output the proposal as JSON instead of text",
    )
    report_parser.add_argument(
        "--apply",
        action="store_true",
        help="Apply proposed routing changes to .synlynk/policy.json",
    )

    backfill_parser = capability_sub.add_parser(
        "backfill",
        help="Classify historical tasks into Open SFIA taxonomy and sync multi-model window",
    )
    backfill_parser.add_argument(
        "--dry-run",
        action="store_true",
        dest="dry_run",
        help="Preview SFIA mappings, attribution, and model status without modifying database",
    )
    backfill_parser.add_argument(
        "--force",
        action="store_true",
        dest="force",
        help="Re-classify ratings even if already assigned an SFIA code",
    )
    backfill_parser.add_argument(
        "--min-sample",
        type=int,
        default=5,
        dest="min_sample",
        help="Minimum sample size floor before active status is reported (default: 5)",
    )
    backfill_parser.add_argument(
        "--lookback-days",
        type=int,
        default=30,
        dest="lookback_days",
        help="Sliding window lookback period in days for active models (default: 30)",
    )

    pack_parser = capability_sub.add_parser(
        "export-pack",
        help="Export verifiable capability pack snapshot for edge and preflight routing",
    )
    pack_parser.add_argument(
        "--output",
        dest="output",
        help="Target JSON file path for exported capability pack (defaults to stdout)",
    )
    pack_parser.add_argument(
        "--min-sample",
        type=int,
        default=5,
        dest="min_sample",
        help="Minimum sample size floor before active status is reported (default: 5)",
    )

    preflight_parser = subparsers.add_parser(
        "preflight",
        help="Evaluate task prompt and recommend optimal harness/model with empirical trade-offs",
    )
    preflight_parser.add_argument("prompt", help="Natural language prompt or task description")
    preflight_parser.add_argument(
        "--optimize-for",
        choices=["balanced", "quality", "cost", "quota"],
        default="balanced",
        dest="optimize_for",
        help="Optimization preference (balanced, quality, cost, quota)",
    )
    preflight_parser.add_argument(
        "--json",
        action="store_true",
        dest="as_json",
        help="Output raw pre-flight recommendation JSON",
    )
    preflight_parser.add_argument(
        "--pack",
        dest="pack_path",
        help="Path to custom capability pack snapshot JSON file",
    )

    instructions_parser = subparsers.add_parser(
        "instructions", help="Manage synlynk instruction files across AI tools"
    )
    instructions_sub = instructions_parser.add_subparsers(dest="instructions_action")
    instr_status_parser = instructions_sub.add_parser(
        "status", help="Show status of all tracked instruction files"
    )
    instr_status_parser.add_argument(
        "--pre-commit",
        action="store_true",
        dest="pre_commit",
        help="Fail with exit 1 if drift is detected (for git hooks)",
    )
    instr_diff_parser = instructions_sub.add_parser(
        "diff", help="Show user/tool content outside synlynk sections"
    )
    instr_diff_parser.add_argument("file", nargs="?", default=None,
                                   help="Specific file to diff (default: all)")
    instr_update_parser = instructions_sub.add_parser(
        "update", help="Re-generate synlynk sections and refresh manifest"
    )
    instr_update_parser.add_argument("file", nargs="?", default=None,
                                     help="Specific file to update (default: all)")
    instr_register_parser = instructions_sub.add_parser(
        "register", help="Backfill the manifest from existing synlynk sections"
    )
    instr_register_parser.add_argument("file", nargs="?", default=None,
                                       help="Specific file to register (default: all)")
    instr_ack_parser = instructions_sub.add_parser(
        "ack", help="Acknowledge an INSTRUCTION_DRIFT sentinel event"
    )
    instr_ack_parser.add_argument(
        "file", nargs="?", default=None, help="File to acknowledge drift for"
    )
    instr_ack_parser.add_argument(
        "--pre-commit",
        action="store_true",
        dest="pre_commit",
        help="Fail with exit 1 if unacknowledged drift is detected (for git hooks)",
    )

    marketing_parser = subparsers.add_parser("marketing", help="Manage marketing automations and release collateral")
    marketing_sub = marketing_parser.add_subparsers(dest="marketing_action")
    ceremony_parser = marketing_sub.add_parser("ceremony", help="Execute marketing release ceremony")
    ceremony_parser.add_argument("--version", help="Explicit version string e.g. 0.20.0")
    ceremony_parser.add_argument("--dry-run", action="store_true", help="Report updates without modifying files")
    ceremony_parser.add_argument("--skip-build", action="store_true", help="Skip static website build verification")

    sync_pr_parser = marketing_sub.add_parser("sync-pr", help="Synchronize blog post for merged pull request")
    sync_pr_parser.add_argument("pr_number", help="Pull request number (e.g. 1558)")
    sync_pr_parser.add_argument("--dry-run", action="store_true", help="Report updates without modifying files")

    parser._synlynk_help_parsers = {
        "harness": harness_parser,
        "agent": agent_parser,
        "configure": configure_parser,
        "config": config_parser,
        "daemon": daemon_parser,
        "goal": goal_parser,
        "identity": identity_parser,
        "events": events_parser,
        "session": session_parser,
        "instructions": instructions_parser,
        "local": local_parser,
        "media": media_parser,
        "models": models_parser,
        "domain": domain_parser,
        "relay": relay_parser,
        "relay_hub": relay_hub_p,
        "relay_device": relay_device_p,
        "run": run_parser,
        "team": team_parser,
        "worktree": worktree_parser,
        "swarm": swarm_parser,
        "marketing": marketing_parser,
        "tool": tool_parser,
        "pack": pack_parser,
        "impact": impact_parser,
        "mesh": mesh_parser,
        "spike": spike_parser,
        "state": state_parser,
        "whoami": whoami_parser,
    }

    roles_parser = subparsers.add_parser(
        "roles", help="Show agent role table and directive file fence status")
    roles_parser.add_argument(
        "--fix", action="store_true",
        help="Write missing role fences and repair stale/missing SOP sections in directive files")

    release_parser = subparsers.add_parser('release', help='Cut a named release')
    release_parser.add_argument('--dry-run', action='store_true')
    release_parser.add_argument('--version', help='Explicit version string e.g. 0.11.0')
    release_parser.add_argument('--minor', action='store_true', help='Bump minor instead of patch')
    release_parser.add_argument('--role', default='dev')
    release_parser.add_argument(
        '--check-docs', action='store_true',
        help='Validate README against release metadata without cutting a release')
    release_parser.add_argument(
        '--pr-mode', action='store_true',
        help='Allow collected-test-count drift when README.md is unchanged from the PR base')
    release_parser.add_argument(
        '--waive', action='append', default=[],
        help='Skip a waivable README check: check=reason (repeatable)')
    release_parser.add_argument(
        '--auto-publish', action='store_true',
        help='Automatically create/push git tag and publish GitHub release')
    release_parser.add_argument(
        '--post-release', action='store_true',
        help='Execute autonomous post-release SOP (tagging, GitHub release, collateral sync, milestone closeout)')
    release_sub = release_parser.add_subparsers(dest="release_action")
    request_approval = release_sub.add_parser(
        "request-approval", help="Request human approval for a release candidate")
    request_approval.add_argument("--version", required=True)
    request_approval.add_argument("--role", choices=("pm", "tpm"), default=argparse.SUPPRESS)

    release_split_parser = subparsers.add_parser("release-split", help="Manage release splits (gh:#5525)")
    release_split_sub = release_split_parser.add_subparsers(dest="release_split_action")
    rsa = release_split_sub.add_parser("approve", help="Approve mid-phase release split (pm role only)")
    rsa.add_argument("--goal", required=True, dest="goal_id", help="Goal ID")
    rsa.add_argument("--phase", required=True, dest="phase", help="Phase to approve splitting")
    rsa.add_argument("--role", default="pm", help="Role executing approval (default: pm)")

    viz_parser = subparsers.add_parser("viz", help="Open Vizor dashboard for this workspace")
    viz_parser.add_argument("--serve", action="store_true",
                            help="Start the Vizor server directly in the foreground")
    viz_parser.add_argument("--port", type=int, default=None,
                            help="Port to bind Vizor server to (default: configured port or 27472)")
    viz_parser.add_argument("--install", action="store_true",
                            help="Install the Vizor daemon as an OS-supervised background service")
    viz_parser.add_argument("--ensure", action="store_true",
                            help="Install or restart Vizor when it is down, stale, stopped, or on another version")
    viz_parser.add_argument("--uninstall", action="store_true",
                            help="Uninstall the Vizor daemon service")
    viz_parser.add_argument("--daemon-status", action="store_true",
                            help="Report Vizor daemon install/running state")
    viz_parser.add_argument("--hosted", action="store_true",
                            help="Show the fail-closed hosted Vizor placeholder")

    autonomy_parser = subparsers.add_parser(
        "autonomy", help="View or set the workspace autonomy dial (manual/supervised/autonomous)")
    autonomy_sub = autonomy_parser.add_subparsers(dest="autonomy_action")
    autonomy_sub.add_parser("show", help="Show the current autonomy mode")
    autonomy_sub.add_parser("status", help="Show agent autonomy levels across the workspace")
    autonomy_set_parser = autonomy_sub.add_parser("set", help="Set the autonomy mode")
    autonomy_set_parser.add_argument(
        "mode", choices=["manual", "supervised", "autonomous"])
    promote_parser = autonomy_sub.add_parser("promote", help="Promote an agent to a higher autonomy tier")
    promote_parser.add_argument("--agent", required=True, help="Agent ID or role to promote")
    promote_parser.add_argument("--to", required=True, choices=["L1_ADVISORY", "L2_GATED", "L3_AUTONOMOUS"], help="Target autonomy tier")
    demote_parser = autonomy_sub.add_parser("demote", help="Demote an agent to a lower autonomy tier")
    demote_parser.add_argument("--agent", required=True, help="Agent ID or role to demote")
    demote_parser.add_argument("--reason", default="Manual operator demotion", help="Demotion rationale")

    board_parser = subparsers.add_parser(
        "board", help="Sovereign Board governance: Ed25519-signed proposal ledger")
    board_sub = board_parser.add_subparsers(dest="board_action")
    board_propose_parser = board_sub.add_parser("propose", help="Create a new board proposal")
    board_propose_parser.add_argument(
        "--gate", required=True,
        choices=["master_goal", "spec_ratification", "release_tag", "budget_topup", "board_admission"])
    board_propose_parser.add_argument("--title", required=True)
    board_propose_parser.add_argument("--description", default="")
    board_propose_parser.add_argument("--budget", type=float, default=0.0, dest="budget")
    board_sign_parser = board_sub.add_parser("sign", help="Sign a pending proposal as the Genesis Chair")
    board_sign_parser.add_argument("proposal_id")
    board_sign_parser.add_argument("--key-path", default=None, dest="key_path")
    board_show_parser = board_sub.add_parser("show", help="Show a proposal's current state")
    board_show_parser.add_argument("proposal_id")

    concierge_parser = subparsers.add_parser(
        "concierge", help="Concierge Agent: synthesize structured feature proposals from answers")
    concierge_sub = concierge_parser.add_subparsers(dest="concierge_action")
    concierge_synth_parser = concierge_sub.add_parser(
        "synthesize", help="Synthesize a GitHub-issue-ready feature proposal")
    concierge_synth_parser.add_argument("--title", required=True)
    concierge_synth_parser.add_argument("--problem", default="")
    concierge_synth_parser.add_argument("--scope", default="")
    concierge_synth_parser.add_argument("--criteria", default="")
    concierge_synth_parser.add_argument("--out", default=None, help="Write output to this file instead of stdout")

    hook_parser = subparsers.add_parser("hook", help="Session hook dispatcher for external agents")
    hook_parser.add_argument("agent", help="Agent name (e.g. claude)")
    hook_parser.add_argument("event", help="Hook event name (e.g. Stop, SessionEnd)")

    from synlynk.addon import list_available_addons as _list_available_addons
    addon_parser = subparsers.add_parser(
        "addon", help="Turnkey plug-and-play add-on bundles (quality, security, observability)")
    addon_sub = addon_parser.add_subparsers(dest="addon_action")
    addon_sub.add_parser("list", help="List available add-on bundles")
    addon_install_parser = addon_sub.add_parser("install", help="Install an add-on bundle")
    addon_install_parser.add_argument("bundle", choices=_list_available_addons())

    context_parser = subparsers.add_parser("context", help="Context compaction commands")
    context_subparsers = context_parser.add_subparsers(dest="context_action")

    checkpoint_parser = context_subparsers.add_parser("checkpoint", help="Write a resumption-ledger checkpoint")
    checkpoint_parser.add_argument("--story-id", required=True)

    pack_parser = context_subparsers.add_parser("pack", help="Build and print a task-boundary context pack")
    pack_parser.add_argument("--story-id", required=True)
    pack_parser.add_argument("--task-description", required=True)
    pack_parser.add_argument("--auto-checkpoint", action="store_true")


    def format_root_help() -> str:
        return (
            "synlynk: The Universal Context Switchboard for AI Devs\n\n"
            "Core Commands:\n"
            "  init       Initialize synlynk in a repository\n"
            "  scan       Scan and classify repository signals\n"
            "  dispatch   Dispatch autonomous task execution to agents\n"
            "  jobs       Inspect and stream job execution and status\n"
            "  status     Display workspace health, goals, and burn rate\n"
            "  doctor     Run diagnostic health checks\n"
            "  heal       Auto-heal drifting state, worktrees, and docs\n"
            "  probe      Probe ambient harness capabilities and drift\n\n"
            "Advanced & Experimental:\n"
            "  Use 'synlynk help --all' to view operational tools (pr, story, goal, policy).\n"
            "  Pass '--experimental' to unlock experimental prototype commands.\n"
        )

    parser.format_help = format_root_help
    _apply_tier0_one_line_descriptions(parser)
    _bind_unknown_command_hint(parser)
    return parser


PROPOSAL_VERBS = ("list", "approve", "hold", "revise", "drop", "reorder", "pin")
# Everything but `list` writes, so everything but `list` is gated.
PROPOSAL_MUTATING_VERBS = tuple(v for v in PROPOSAL_VERBS if v != "list")
# Companion's own read-only verb set, used only by companion_proposal_view
# below. This is a separate function surface from cmd_proposal, not a flag on
# it: there is no "origin" concept anywhere on the CLI path, so there is
# nothing a caller of cmd_proposal could set, trust, or spoof to reach or
# escape a Companion gate from here.
COMPANION_READ_VERBS = ("list",)
PROPOSAL_ERROR_EXIT = 1
PROPOSAL_REFUSED_EXIT = 2


def check_proposal_authority(verb, role, repo_path=".") -> None:
    """Apply the Proposal Studio role gate to one mutating verb.

    Raise PermissionError on refusal. Per the native-skill surface spec (T26):
    mutating verbs need the studio's ``roadmap_edit`` authority. ``approve`` is
    the proposal's release gesture, so a role carrying merge authority
    (``can_merge``, default ``qa``) clears it too. Approve is still not
    ``synlynk release``; it resolves the ticket, it cuts nothing.

    This is the only gate on the CLI path — there is no invocation-origin
    concept here. Companion read-only access is a different function
    entirely (companion_proposal_view), not a mode of this one.
    """
    from synlynk.policy import check_authority

    if verb not in PROPOSAL_MUTATING_VERBS:
        return

    actions = ["roadmap_edit"]
    if verb == "approve":
        actions.append("merge")

    reasons = []
    for action in actions:
        result = check_authority(action, role=role, repo_path=repo_path)
        if result.allowed:
            return
        reasons.append(result.reason or f"role {role!r} is not authorized for {action!r}")
    raise PermissionError(f"Proposal {verb} refused: " + "; ".join(reasons))


def companion_proposal_view(verb="list", *, repo_path=".", conn=None) -> dict:
    """In-process, read-only entrypoint for the Companion surface.

    Companion is read-only and non-executing by construction: this function's
    body only ever calls ``roadmap_studio.studio_data`` — there is no branch
    here that reaches ``approve_ticket``/``hold_ticket``/``revise_ticket``/
    ``drop_story``/``reorder_stories``/``pin_story``, so no value of ``verb``
    (nor any flag, env var, or future refactor of this function alone) can
    make this entrypoint mutate anything. Mutating access is cmd_proposal's
    job, reached only from the CLI path, never from here.
    """
    from synlynk import roadmap_studio

    if verb not in COMPANION_READ_VERBS:
        raise PermissionError(
            f"Companion view refused: {verb!r} is not a Companion-readable verb; "
            f"Companion may only call {', '.join(COMPANION_READ_VERBS)}."
        )
    return roadmap_studio.studio_data(repo_path, conn=conn)


def cmd_proposal(
    verb,
    *,
    role="pm",
    repo_path=".",
    conn=None,
    ticket_id=None,
    story_id=None,
    instructions="",
    ordered_story_ids=None,
    as_json=False,
) -> int:
    """Thin wrappers around synlynk/roadmap_studio.py for the Proposal Studio gestures."""
    from synlynk import roadmap_studio

    if verb not in PROPOSAL_VERBS:
        print(
            f"Error: unknown proposal verb {verb!r}; expected one of {', '.join(PROPOSAL_VERBS)}",
            file=sys.stderr,
        )
        return PROPOSAL_ERROR_EXIT

    try:
        check_proposal_authority(verb, role, repo_path=repo_path)
    except PermissionError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return PROPOSAL_REFUSED_EXIT

    needs_ticket = verb in ("approve", "hold", "revise", "reorder", "pin")
    if needs_ticket and ticket_id is None:
        print(f"Error: proposal {verb} requires --ticket-id", file=sys.stderr)
        return PROPOSAL_ERROR_EXIT
    if verb in ("drop", "pin") and not story_id:
        print(f"Error: proposal {verb} requires --story-id", file=sys.stderr)
        return PROPOSAL_ERROR_EXIT
    if verb == "reorder" and not ordered_story_ids:
        print("Error: proposal reorder requires at least one --story-id", file=sys.stderr)
        return PROPOSAL_ERROR_EXIT

    try:
        if verb == "list":
            result = roadmap_studio.studio_data(repo_path, conn=conn)
        elif verb == "approve":
            result = roadmap_studio.approve_ticket(ticket_id, repo_path, conn=conn)
        elif verb == "hold":
            result = roadmap_studio.hold_ticket(ticket_id, repo_path, conn=conn)
        elif verb == "revise":
            result = roadmap_studio.revise_ticket(ticket_id, instructions or "", repo_path, conn=conn)
        elif verb == "drop":
            result = roadmap_studio.drop_story(story_id, repo_path, conn=conn)
        elif verb == "reorder":
            result = roadmap_studio.reorder_stories(
                ticket_id, list(ordered_story_ids or []), repo_path, conn=conn
            )
        else:  # pin
            result = roadmap_studio.pin_story(ticket_id, story_id, repo_path, conn=conn)
    except KeyError as exc:
        print(f"Error: {exc.args[0] if exc.args else exc}", file=sys.stderr)
        return PROPOSAL_ERROR_EXIT
    except (ValueError, TypeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return PROPOSAL_ERROR_EXIT

    if as_json:
        print(json.dumps(result, indent=2, default=str))
        return 0
    _print_proposal_result(verb, result)
    return 0


def _print_proposal_result(verb, result) -> None:
    if verb == "list":
        tickets = result.get("tickets", [])
        if not tickets:
            print("No open or held release proposals.")
        for ticket in tickets:
            print(f"#{ticket['id']}  {ticket.get('release_version')}  [{ticket.get('status')}]"
                  f"  {ticket.get('theme') or ''}".rstrip())
            for story in ticket.get("stories", []):
                print(f"    {story.get('story_id')}  {story.get('title')}")
        backlog = result.get("backlog", [])
        maintainer = result.get("maintainer_proposals", [])
        print(f"Backlog pool: {len(backlog)} story(ies); maintainer proposals: {len(maintainer)}")
        return
    if verb == "approve":
        print(f"Proposal #{result['ticket_id']} approved; "
              f"{result.get('promoted_count', 0)} story(ies) promoted. "
              f"This resolves the ticket; it does not cut a release.")
        return
    if verb == "revise":
        print(f"Proposal #{result['ticket_id']} revision instructions: {result.get('instructions')}")
        print("Not persisted (mirrors the GitHub-comment /revise path).")
        return
    if verb == "hold":
        print(f"Proposal #{result['ticket_id']} held.")
        return
    if verb == "drop":
        print(f"Story {result['story_id']} dropped from the proposal pool.")
        return
    if verb == "reorder":
        print(f"Proposal #{result['ticket_id']} reordered: "
              f"{', '.join(result.get('ordered_story_ids', []))}")
        return
    print(f"Story {result['story_id']} pinned into proposal #{result['ticket_id']}"
          + (" (over the 5-story cap)" if result.get("over_cap") else "") + ".")


def cmd_home(args) -> None:
    """Display or switch the active home harness with Sovereign Drain-to-Boundary protocol."""
    from synlynk import load_config
    from synlynk.context import detect_active_home_harness
    from synlynk.handover import execute_home_handover, load_handover_state

    cfg = load_config() if callable(load_config) else {}
    target = getattr(args, "harness", None)
    force = getattr(args, "force", False)

    if target:
        result = execute_home_handover(target, force=force)
        if result.get("status") == "noop":
            print(f"  ℹ {result.get('message')}")
        else:
            print(f"  ✓ Home harness switched to: {result['incoming_harness']}")
            if result.get("draining"):
                print(f"  ⏳ Outgoing harness '{result['outgoing_harness']}' marked as DRAINING (finishing story {result['active_story_id']}, est: {result['drain_horizon_minutes']}m)")
            print(f"  ✓ .synlynk/context.md refreshed with {result['incoming_harness']} as Active Home Conductor")
    else:
        current_cfg = cfg.get("home_harness", "not configured")
        detected = detect_active_home_harness(cfg)
        handover = load_handover_state()
        print("Home Harness Status:")
        print(f"  Configured in .synlynk/config.json : {current_cfg}")
        print(f"  Detected in current session       : {detected}")
        if handover and handover.get("status") == "draining":
            print(f"  ⏳ Drain in progress              : '{handover.get('outgoing_harness')}' finishing story {handover.get('active_story_id')}")
        print("  To switch: synlynk home <claude|agy|codex|grok>")



def _warn_deprecated_harness_flag(argv) -> None:
    if "--agent" in argv and "--harness" not in argv:
        print("  warning: --agent is deprecated, use --harness instead", file=sys.stderr)
    if "--force-agent" in argv and "--force-harness" not in argv:
        print("  warning: --force-agent is deprecated, use --force-harness instead", file=sys.stderr)
    if "--to-agent" in argv and "--to-harness" not in argv:
        print("  warning: --to-agent is deprecated, use --to-harness instead", file=sys.stderr)


def _command_from_argv(argv):
    """Return the first positional token, which is the top-level command."""
    for token in argv:
        if token == "--":
            return None
        if not token.startswith("-"):
            return token
    return None


def _is_observe_upgrade_request(cli_tokens) -> bool:
    """Return whether this invocation asks for the read-only observe report."""
    if _command_from_argv(cli_tokens) != "upgrade":
        return False
    parser = build_parser(selected_command="upgrade")
    try:
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            args, _unknown = parser.parse_known_args(cli_tokens)
    except (SystemExit, argparse.ArgumentError):
        return False
    return getattr(args, "command", None) == "upgrade" and bool(getattr(args, "observe", False))


def _run_fast_observability_command(cli_tokens, selected_command):
    """Run the two read-only observability commands without legacy imports.

    ``synlynk`` historically populated :mod:`synlynk` with every command
    implementation before dispatching.  Keep that compatibility path for the
    full command surface, but let the common jobs/status probes stop after
    importing only their own implementation modules.
    """
    if selected_command not in {"jobs", "status"}:
        return False

    parser = build_parser(selected_command=selected_command)
    args = parser.parse_args(cli_tokens)

    if selected_command == "status":
        if getattr(args, "platform", False) or not getattr(args, "json_output", False):
            return False
        import json  # load_config keeps its historical package-level dependency

        sys.modules["synlynk"].json = json
        from synlynk import _get_db
        from synlynk.capability_roles import _load_capability_roles
        from synlynk.sentinel import _read_sentinel_alerts
        from synlynk.status import cmd_status

        # ``status`` keeps these names late-bound for compatibility with the
        # package facade; seed only the one helper it needs in fast mode.
        _package = sys.modules["synlynk"]
        _package._read_sentinel_alerts = _read_sentinel_alerts
        _package._load_capability_roles = _load_capability_roles
        conn = _get_db(read_only=True)
        try:
            cmd_status(
                db_conn=conn,
                json_output=args.json_output,
                include_worktree_hint=False,
            )
        finally:
            conn.close()
        return True

    # Handoff/reap/summary/stalled have side effects or legacy file-backed
    # behavior; leave those forms on the established compatibility path.
    if (
        getattr(args, "jobs_cmd", None) is not None
        or getattr(args, "summary", None)
        or getattr(args, "stalled", False)
        or getattr(args, "watch", False)
    ):
        return False

    # The established jobs command reconciles the legacy jobs.json ledger as
    # well as daemon_jobs.  Keep that path whenever either source contains
    # data; the fast renderer is only safe for an entirely empty workspace.
    if os.path.exists(os.path.join(".synlynk", "jobs.json")):
        return False

    from synlynk import _get_db

    conn = _get_db(migrate=False)
    try:
        try:
            rows = conn.execute(
                "SELECT job_id, agent, story_id, status, enqueued_at, exit_code, "
                "context_mode, requires_gh_write, gh_write_verified "
                "FROM daemon_jobs ORDER BY enqueued_at DESC LIMIT 50"
            ).fetchall()
        except Exception:
            rows = []
    finally:
        conn.close()

    if not rows:
        print("No jobs found. Use `synlynk dispatch <agent> --task <task>` to start one.")
        return True

    # Non-empty daemon ledgers still need the established reconciliation and
    # rendering path so stale PIDs and terminal states are refreshed before
    # being displayed.
    return False



class _RepositoryPrerequisiteError(SystemExit):
    """An expected CLI failure that the user can fix locally."""


def _dispatch_command(argv=None) -> None:
    import synlynk as _package

    cli_tokens = list(argv) if argv is not None else sys.argv[1:]
    if cli_tokens == ["--version"]:
        from synlynk._constants import VERSION

        print(f"synlynk {VERSION}")
        return

    selected_command = _command_from_argv(cli_tokens)
    if _is_observe_upgrade_request(cli_tokens):
        # Observe mode is read-only: handle it before the update check, job
        # reconciliation, and staleness probe so the target is never touched.
        from synlynk.upgrade_observe import observe_workspace_upgrade

        args = build_parser(selected_command).parse_args(cli_tokens)
        if getattr(args, "observe", False):
            report = observe_workspace_upgrade(getattr(args, "repo", "."))
            print(report["report_text"])
            sys.exit(0)
    if selected_command == "plan":
        from synlynk.planning.cli import run as run_plan

        return run_plan(build_parser(selected_command="plan").parse_args(cli_tokens))
    if selected_command == "init":
        from synlynk.wizard import ensure_safe_init_cwd

        try:
            ensure_safe_init_cwd()
        except RuntimeError as exc:
            print(f"error: {exc}", file=sys.stderr)
            raise _RepositoryPrerequisiteError(2) from exc
    needs_repo = selected_command in {"doctor", "status", "launch"} and not (
        selected_command == "status" and "--platform" in cli_tokens
    )
    if needs_repo and not any(flag in cli_tokens for flag in ("-h", "--help")):
        repo = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"], capture_output=True, check=False
        )
        if repo.returncode:
            print(
                f"error: synlynk {selected_command} requires a Git repository. Run git init first.",
                file=sys.stderr,
            )
            raise _RepositoryPrerequisiteError(2)

    # Reporting is read-only until the user explicitly files or saves a draft.
    if selected_command != "report":
        try:
            from synlynk.upgrade import check_for_updates_background, get_update_notice

            if selected_command not in {"jobs", "status"}:
                check_for_updates_background()
            notice = get_update_notice()
            if notice and sys.stderr.isatty() and not any(t in cli_tokens for t in ["--json", "pack", "--raw"]):
                print(f"\n  {notice}\n", file=sys.stderr)
        except Exception:
            pass

    fast_entrypoint = _package._FAST_CLI
    if cli_tokens and cli_tokens[0] == "help":
        parser = build_parser(selected_command="help" if fast_entrypoint else None)
        args = parser.parse_args(cli_tokens)
        from synlynk.taxonomy import format_tiered_help
        print(format_tiered_help(args.group, include_all=args.all))
        return
    if _package._FAST_CLI:
        # Keep the common metadata/error paths free of the legacy import graph.
        # A real command is parsed lazily after those imports, using only its
        # own registration block.
        if "--help" in cli_tokens or selected_command not in _TOP_LEVEL_COMMANDS:
            parser = build_parser(selected_command=selected_command)
            parser.parse_args(cli_tokens)
        if _run_fast_observability_command(cli_tokens, selected_command):
            return
        _package._load_legacy_imports()
        _package._FAST_CLI = False

    from synlynk.capability_sweep import cmd_capability_sweep
    from synlynk.db import cmd_story_done
    from synlynk.policy_cli import cmd_policy_check_merge, cmd_policy_gate_status, cmd_policy_show, cmd_policy_sync_branch_protection
    from synlynk.charters import cmd_charters_adapt

    from synlynk import (
        HARNESS_CAPABILITY_BASELINES,
        VERSION,
        SynlynkDaemon,
        SynlynkRelay,
        _CYAN,
        _GREEN,
        _RESET,
        _daemon_install_service,
        _daemon_uninstall_service,
        _reconcile_jobs,
        _update_config,
        checkpoint,
        cmd_agent_add,
        cmd_agent_configure,
        cmd_agent_list,
        cmd_agent_run,
        cmd_harness_add,
        cmd_harness_configure,
        cmd_harness_list,
        cmd_harness_run,
        cmd_audit_docs,
        cmd_decide,
        cmd_heal,
        cmd_doctor,
        cmd_exit,
        cmd_identity_init,
        cmd_identity_init_role,
        cmd_identity_list,
        cmd_instructions_ack,
        cmd_instructions_diff,
        cmd_instructions_register,
        cmd_instructions_status,
        cmd_instructions_update,
        cmd_jobs,
        cmd_jobs_handoff,
        cmd_jobs_reap,
        cmd_backfill_capability_ratings,
        cmd_join,
        cmd_launch,
        cmd_launch_ftue,
        cmd_logs,
        cmd_migrate,
        cmd_pr_check,
        cmd_probe,
        cmd_relay_broadcast,
        cmd_relay_start,
        cmd_release,
        cmd_marketing_ceremony,
        cmd_marketing_sync_pr,
        cmd_repair,
        cmd_roadmap_add,
        cmd_roadmap_check,
        cmd_roadmap_update,
        cmd_roles,
        cmd_run_trio,
        cmd_scan,
        cmd_cost_log,
        cmd_quota_tpm_view,
        cmd_score_add,
        cmd_score_attest,
        cmd_score_list,
        cmd_shell,
        cmd_status as cmd_project_status,
        cmd_story_create,
        cmd_story_draft,
        cmd_story_list,
        cmd_story_ready,
        cmd_story_update,
        cmd_sync,
        cmd_configure_agent,
        cmd_team_status,
        cmd_watch,
        dispatch_agent,
        exec_command,
        init,
        sentinel_clear,
        sentinel_list,
        upgrade,
        wizard_init,
    )
    from synlynk.events import cmd_events_tail
    from synlynk.status import cmd_status as cmd_ecosystem_status
    from synlynk.viz import cmd_viz
    from synlynk.scheduler import cmd_schedule
    from synlynk.db import cmd_credit_grant
    _cmd_name = None
    for tok in cli_tokens:
        if not tok.startswith("-"):
            _cmd_name = tok
            break
    _repo_initialized = os.path.exists(".synlynk/config.json") or os.path.exists(".synlynk/workspace.json")
    if (
        not _should_skip_reconciliation()
        and _cmd_name != "report"
        and (_repo_initialized or _cmd_name != "init")
    ):
        if _cmd_name not in {"jobs", "status", "start"}:
            _reconcile_jobs()
        try:
            from synlynk.capability_watch import spawn_staleness_check_thread
            from synlynk import _get_db, load_config

            _watch_conn = _get_db()
            spawn_staleness_check_thread(_watch_conn, load_config())
        except Exception:
            pass  # staleness checks are best-effort; never block a real command on this
    parser = build_parser(selected_command=selected_command if fast_entrypoint else None)
    args = parser.parse_args(cli_tokens)
    help_parsers = getattr(parser, "_synlynk_help_parsers", {})
    _warn_stale_repo_version(VERSION)

    from synlynk.taxonomy import EXPERIMENTAL_COMMANDS
    if (
        getattr(args, "command", None) in EXPERIMENTAL_COMMANDS
        and not getattr(args, "experimental", False)
        and not os.environ.get("SYNLYNK_EXPERIMENTAL")
    ):
        print(
            f"Notice: '{args.command}' is an experimental prototype. Use 'synlynk --experimental {args.command} ...' to proceed.",
            file=sys.stderr,
        )
        sys.exit(1)

    if args.command == "init":
        fresh_domain_workspace = not getattr(args, "dry_run", False) and not any(
            os.path.exists(path) for path in (".synlynk/config.json", ".synlynk/workspace.json")
        )

        def enroll_new_domain_workspace():
            if fresh_domain_workspace:
                from synlynk.domain_pack_activation import GateError, enroll

                try:
                    enroll(".")
                except GateError as exc:
                    parser.exit(1, f"Error: {exc}\n")

        if getattr(args, "brownfield", False):
            from synlynk.coldstart import run_brownfield_init
            res = run_brownfield_init(
                repo_root=".",
                interactive=not getattr(args, "force", False),
                dry_run=getattr(args, "dry_run", False),
                force=getattr(args, "force", False),
                replace_generated_docs=getattr(args, "replace_generated_docs", False),
            )
            if res.get("success"):
                enroll_new_domain_workspace()
                print(f"\n✦ Brownfield Ingestion complete. Stack: {res.get('stack')}, Tests: {res.get('test_command')}, Hotspots: {len(res.get('hotspots', []))} files.")
            return
        elif getattr(args, "quickstart", False):
            from synlynk.coldstart import run_ftue_journey
            res = run_ftue_journey(dry_run=getattr(args, "dry_run", False))
            if res.get("first_win_task"):
                enroll_new_domain_workspace()
                print(f"\n✦ FTUE Onboarding complete. First win prepared on {res['first_win_task'].get('branch')}.")
            return
        elif getattr(args, "wizard", False):
            wizard_init(
                dry_run=getattr(args, "dry_run", False),
                discover=getattr(args, "discover", False),
                issue_tracking=getattr(args, "issue_tracking", None),
            )
            if os.path.exists(".synlynk/workspace.json"):
                enroll_new_domain_workspace()
        else:
            agents = [a.strip() for a in args.agents.split(",") if a.strip()]
            if getattr(args, "docs_dir", None):
                # Write docs_dir to config before init() runs so _docs_dir() picks it up
                os.makedirs(".synlynk", exist_ok=True)
                _update_config({"project_docs_dir": args.docs_dir})
            init(force=args.force, agents=agents, mode=args.mode,
                 org=args.org, repo=args.repo, project_id=args.project_id,
                 issue_tracking=getattr(args, "issue_tracking", None),
                 non_interactive=getattr(args, "non_interactive", False),
                 dry_run=getattr(args, "dry_run", False),
                 replace_generated_docs=getattr(args, "replace_generated_docs", False))
            if any(os.path.exists(path) for path in (".synlynk/config.json", ".synlynk/workspace.json")):
                enroll_new_domain_workspace()
    elif args.command == "onboard":
        if getattr(args, "onboard_action", None) == "repair":
            from synlynk.onboard_repair import cmd_onboard_repair
            sys.exit(cmd_onboard_repair(dry_run=not getattr(args, "apply", False)))
        help_parsers.get("onboard", parser).print_help()
    elif args.command == "new":
        from synlynk.greenfield.orchestrator import GreenfieldOrchestrator
        raw_intent = getattr(args, "intent", "") or ""
        if not raw_intent and not getattr(args, "non_interactive", False):
            try:
                raw_intent = input("What would you like to build? ").strip()
            except (EOFError, KeyboardInterrupt):
                print("\nAborted.")
                sys.exit(1)
        if not raw_intent:
            raw_intent = "A new software project built with autonomous multi-agent governance"
        
        target_dir = getattr(args, "name", None) or "."
        if target_dir != "." and not os.path.exists(target_dir):
            os.makedirs(target_dir, exist_ok=True)
            
        orchestrator = GreenfieldOrchestrator(target_dir)
        orchestrator.run(
            raw_intent,
            project_name=getattr(args, "name", None),
            fast_forward=getattr(args, "fast_forward", False),
            github_repo=getattr(args, "github_repo", None),
        )
        return
    elif args.command == "brainstorm":
        cmd_brainstorm(args)
    elif args.command == "brief":
        cmd_brief(args)
    elif args.command == "exec":
        force = getattr(args, 'force', False)
        sys.exit(exec_command(args.cmd, force=force))
    elif args.command == "gh":
        from synlynk.gh_role import cmd_gh
        if getattr(args, "shim_env", False) or getattr(args, "shim_install", False):
            from synlynk import gh_shim
            if getattr(args, "shim_env", False):
                print(gh_shim.shim_env(role=getattr(args, "role", None)))
            else:
                print(f"Installed gh shim in {gh_shim.install_shim()}")
            sys.exit(0)
        gh_args = getattr(args, "gh_args", []) or []
        if gh_args and gh_args[0] == "sync-roadmap":
            allowed_flags = {"--dry-run", "--backfill"}
            unsupported = [token for token in gh_args[1:] if token not in allowed_flags]
            if unsupported:
                print(
                    "usage: synlynk gh sync-roadmap [--dry-run] [--backfill]",
                    file=sys.stderr,
                )
                print(
                    f"error: unrecognized argument: {unsupported[0]}",
                    file=sys.stderr,
                )
                sys.exit(2)
            from synlynk.gh_sync_cli import cmd_sync_roadmap
            from synlynk.github_repo import resolve_owner_repo
            owner, repo = resolve_owner_repo()
            cmd_sync_roadmap(
                dry_run="--dry-run" in gh_args,
                backfill="--backfill" in gh_args,
                owner=owner,
                repo=repo,
                role=args.role or "pm",
            )
            sys.exit(0)
        sys.exit(cmd_gh(args.role, gh_args))
    elif args.command == "upgrade":
        if getattr(args, "observe", False):
            from synlynk.upgrade_observe import observe_workspace_upgrade

            report = observe_workspace_upgrade(getattr(args, "repo", "."))
            print(report["report_text"])
            sys.exit(0)
        if getattr(args, "all_workspaces", False):
            from synlynk.upgrade import upgrade_all

            sys.exit(
                upgrade_all(
                    yes=getattr(args, "yes", False),
                    dry_run=getattr(args, "dry_run", False),
                )
            )
        upgrade(dry_run=getattr(args, "dry_run", False))
    elif args.command == "fleet":
        from synlynk.fleet_templates import FLEET_TEMPLATES, apply_fleet_template, list_fleet_templates

        action = getattr(args, "fleet_action", None)
        if action == "list":
            for template_name in list_fleet_templates():
                template = FLEET_TEMPLATES[template_name]
                print(f"{template_name}: {template['name']} — {template['description']}")
        elif action == "apply":
            template = FLEET_TEMPLATES.get(args.template)
            if template is None:
                raise SystemExit(f"Unknown fleet template: {args.template}")
            if args.dry_run:
                print(f"Fleet template: {args.template} ({template['name']})")
                print(f"{'role':<16} {'harness':<10} tasks")
                for role_name, role in template["roles"].items():
                    print(f"{role_name:<16} {role['harness']:<10} {', '.join(role['tasks'])}")
            else:
                result = apply_fleet_template(os.getcwd(), args.template)
                print(f"Applied fleet template '{result['template']}' to .synlynk/config.json")
        else:
            fleet_parser.print_help()
    elif args.command == "uninstall":
        from synlynk.uninstall import execute_uninstall
        res = execute_uninstall()
        print(f"  ✓ {res['message']}")
    elif args.command == "watch":
        action = getattr(args, "action", None)
        if action:
            from synlynk.daemon import WatchDaemon
            w = WatchDaemon()
            if action == "start":
                w.start()
            elif action == "stop":
                w.stop()
            elif action == "status":
                w.status()
            elif action == "restart":
                w.stop()
                w.start()
        else:
            cmd_watch(args)
    elif args.command == "swarm":
        from synlynk.swarm import cmd_swarm_destroy, cmd_swarm_dispatch, cmd_swarm_status, cmd_swarm_lease
        if args.swarm_action == "dispatch":
            cmd_swarm_dispatch(args)
        elif args.swarm_action == "lease":
            cmd_swarm_lease(args)
        elif args.swarm_action == "status":
            cmd_swarm_status(args)
        elif args.swarm_action == "destroy":
            cmd_swarm_destroy(args)
        else:
            swarm_parser.print_help()
    elif args.command == "daemon":
        d = (SynlynkDaemon(autonomous=True) if getattr(args, "autonomous", False)
             else SynlynkDaemon())
        if getattr(args, "install_service", False):
            _daemon_install_service(d)
        elif getattr(args, "uninstall_service", False):
            _daemon_uninstall_service()
        else:
            action = getattr(args, "action", None) or "status"
            if action == "start":
                d.start()
            elif action == "stop":
                d.stop()
            elif action == "status":
                d.status()
            elif action == "restart":
                d.stop()
                d.start()
            elif action == "run":
                from synlynk.daemon import _synlynk_daemon_foreground_main
                _synlynk_daemon_foreground_main()
            else:
                daemon_parser.print_help()
    elif args.command == "checkpoint":
        checkpoint()
    elif args.command == "status":
        if getattr(args, "platform", False):
            cmd_project_status(json_output=args.json_output, platform=True)
        else:
            from synlynk import _get_db
            try:
                db_conn = _get_db(read_only=True)
            except Exception:
                db_conn = None
            cmd_ecosystem_status(
                db_conn=db_conn, json_output=args.json_output
            )
    elif args.command == "backup":
        from synlynk.backup import (
            cmd_backup_create,
            cmd_backup_encrypt,
            cmd_backup_package,
            cmd_backup_verify,
            cmd_backup_verify_encrypted,
        )
        if args.backup_action == "create":
            cmd_backup_create(
                source=args.source, output_dir=args.output_dir, label=args.label
            )
        elif args.backup_action == "verify":
            cmd_backup_verify(args.snapshot)
        elif args.backup_action == "encrypt":
            cmd_backup_encrypt(args.snapshot, args.recipient, args.output_dir)
        elif args.backup_action == "package":
            cmd_backup_package(
                source=args.source,
                output_dir=args.output_dir,
                label=args.label,
                recipient=args.recipient,
            )
        elif args.backup_action == "verify-encrypted":
            cmd_backup_verify_encrypted(args.snapshot, args.keychain_service)
        else:
            help_parsers.get("backup", parser).print_help()
    elif args.command == "snapshot":
        from synlynk.rung_snapshot import (
            cmd_snapshot_backup,
            cmd_snapshot_inventory,
            cmd_snapshot_restore,
            cmd_snapshot_verify,
        )
        if args.snapshot_action == "inventory":
            sys.exit(cmd_snapshot_inventory(
                target=getattr(args, "target", "."),
                json_output=getattr(args, "json_output", False),
            ))
        elif args.snapshot_action == "backup":
            sys.exit(cmd_snapshot_backup(
                target=getattr(args, "target", "."),
                backup_dir=args.backup_dir,
                json_output=args.json_output,
            ))
        elif args.snapshot_action == "verify":
            sys.exit(cmd_snapshot_verify(args.backup_dir))
        elif args.snapshot_action == "restore":
            sys.exit(cmd_snapshot_restore(
                args.backup_dir,
                target=getattr(args, "target", "."),
                apply=getattr(args, "apply", False),
                json_output=args.json_output,
            ))
        else:
            help_parsers.get("snapshot", parser).print_help()
    elif args.command == "state":
        if args.state_action == "inventory":
            from synlynk.state_inventory import cmd_state_inventory

            sys.exit(cmd_state_inventory(
                json_output=args.json_output,
                all_artifacts=getattr(args, "all_artifacts", False),
                reconcile_slug=getattr(args, "reconcile_slug", None),
                apply=getattr(args, "apply", False),
                ignore_conflicts=getattr(args, "ignore_conflicts", False),
                cutoff_days=getattr(args, "cutoff_days", None),
            ))
        elif args.state_action == "promote":
            from synlynk.state_repair import promote_state_db

            print(json.dumps(promote_state_db(
                args.source, args.destination, slug=args.slug, product_id=args.product_id
            ), sort_keys=True))
        elif args.state_action == "quarantine":
            from synlynk.state_repair import quarantine_state_db

            print(json.dumps(quarantine_state_db(
                args.path, slug=args.slug, quarantine_root=args.root, apply=args.apply
            ), sort_keys=True))
        elif args.state_action == "restore":
            from synlynk.state_repair import restore_state_db

            print(json.dumps(restore_state_db(
                args.snapshot,
                args.destination,
                slug=args.slug,
                product_id=args.product_id,
                archive_root=args.archive_root,
                apply=args.apply,
            ), sort_keys=True))
        elif args.state_action == "register":
            from synlynk.state_repair import register_existing_state

            print(json.dumps(register_existing_state(
                args.path, slug=args.slug, product_id=args.product_id
            ), sort_keys=True))
        else:
            help_parsers.get("state", parser).print_help()
    elif args.command == "registry":
        if args.registry_action == "prune":
            from synlynk.state_registry import cmd_registry_prune

            sys.exit(cmd_registry_prune(dry_run=args.dry_run))
        help_parsers.get("registry", parser).print_help()
    elif args.command == "home":
        cmd_home(args)
    elif args.command == "selftest":
        from synlynk.selftest import cmd_selftest

        sys.exit(
            cmd_selftest(
                live=getattr(args, "live", False),
                matrix=getattr(args, "matrix", False),
                budget=getattr(args, "budget", None),
            )
        )
    elif args.command == "config":
        if getattr(args, "config_action", None) == "set":
            from synlynk import cmd_config_set
            cmd_config_set(args.key, args.value)
        elif getattr(args, "config_action", None) == "nudges":
            from synlynk import _update_config, load_config

            cfg = load_config()
            nudges_cfg = cfg.get(
                "nudges", {"enabled": True, "dismissed_ids": [], "last_shown": {}}
            )
            if args.state == "on":
                nudges_cfg["enabled"] = True
            elif args.state == "off":
                nudges_cfg["enabled"] = False
            elif args.state == "reset":
                nudges_cfg = {"enabled": True, "dismissed_ids": [], "last_shown": {}}
            _update_config({"nudges": nudges_cfg})
            print(f"  ✓ nudges {args.state}")
        else:
            config_parser.print_help()
    elif args.command == "sentinel":
        action = getattr(args, 'sentinel_action', None)
        if action == "clear":
            sentinel_clear(
                severity=getattr(args, 'severity', None),
                code=getattr(args, 'code', None),
            )
        else:
            sentinel_list()  # default: list
    elif args.command == "maintainer":
        from synlynk.maintainer import (
            cmd_maintainer_sweep, triage_sentinel_alerts, probe_reproduction,
            cmd_maintainer_burndown, run_maintainer_wake_cycle,
        )
        action = getattr(args, "maintainer_action", None)
        if action == "wake":
            result = run_maintainer_wake_cycle(repo_root=os.getcwd())
            for name, outcome in result.items():
                if outcome.get("skipped"):
                    print(f"  {name}: skipped (disabled)")
                else:
                    print(f"  {name}: mode={outcome.get('mode')} {outcome}")
        elif action == "burndown":
            raise SystemExit(cmd_maintainer_burndown(
                repo_root=os.getcwd(),
                dry_run=bool(getattr(args, "dry_run", False)),
                limit=int(getattr(args, "limit", 50)),
            ))
        elif action == "sweep":
            raise SystemExit(cmd_maintainer_sweep(
                repo_root=os.getcwd(),
                refresh_graph=bool(getattr(args, "refresh_graph", False)),
            ))
        if action == "probe":
            code = getattr(args, "code", "")
            res = probe_reproduction({"code": code})
            status = "reproduced" if res["reproduced"] else "not reproduced"
            print(f"Probe {code}: {status} (exit code {res['exit_code']})")
        else:
            groups = triage_sentinel_alerts(max_age_days=getattr(args, "max_age_days", 7))
            if not groups:
                print("No active sentinel alerts to triage.")
            else:
                print(f"Found {len(groups)} recurring sentinel alert group(s):\n")
                for g in groups:
                    print(f"  [{g['severity']}] {g['code']} ({g['total_occurrences']} occurrences)")
                    for m in g.get("sample_messages", [])[:2]:
                        print(f"    - {m}")
    elif args.command == "dispatch":
        _warn_deprecated_harness_flag(cli_tokens)
        known_agents = sorted(HARNESS_CAPABILITY_BASELINES)
        requested_harness = args.agent
        dispatch_model = args.model
        pass_env = getattr(args, "pass_env", ())
        try:
            resolved_agent_id = None
            if getattr(args, "as_agent", None):
                from synlynk import agent_cli
                resolved_agent_id = agent_cli._resolve_or_exit(args.as_agent)
            from synlynk.dispatch import (
                _infer_dispatch_defaults,
                _infer_task_type,
                _resolve_pass_env,
                _task_opens_pr,
                _task_requires_gh_write,
            )
            _resolve_pass_env(pass_env, task=args.task)
            defaults = _infer_dispatch_defaults(
                args.task,
                story_id=getattr(args, "story_id", None),
                agent=args.agent,
                role=getattr(args, "role", None),
                task_type=getattr(args, "task_type", None),
                requires_gh_write=getattr(args, "requires_gh_write", False),
                base=getattr(args, "base", None),
                grants=getattr(args, "grant", []),
                revokes=getattr(args, "revoke", []),
            )
            if getattr(args, "local_pilot_class", None) and args.agent == "local":
                raise ValueError(
                    "--local-pilot-class requires auto-routing; omit the explicit "
                    "'local' harness so the 20% cohort and isolated runner are enforced"
                )
            if (
                getattr(args, "local_pilot_class", None)
                and not args.agent
                and not resolved_agent_id
            ):
                args.agent = "auto"
            if not args.agent and not resolved_agent_id:
                args.agent = defaults["harness"]
            if not getattr(args, "role", None) and not resolved_agent_id:
                args.role = defaults["role"]

            _effective_requires_gh_write = bool(
                getattr(args, "requires_gh_write", False)
                or _task_requires_gh_write(args.task, getattr(args, "task_type", None))
            )
            _effective_task_type = getattr(args, "task_type", None) or (
                _infer_task_type(args.task) if _effective_requires_gh_write else None
            )
            if args.agent == "auto":
                from synlynk import _get_db
                from synlynk.dispatch import _resolve_dispatch_agent, take_local_pilot_receipt

                db = _get_db(read_only=True)
                try:
                    args.agent = _resolve_dispatch_agent(
                        args.agent,
                        _effective_task_type or "testing",
                        db,
                        task=args.task,
                        role=getattr(args, "role", None) or defaults["role"],
                        requires_gh_write=_effective_requires_gh_write,
                        pilot_class=getattr(args, "local_pilot_class", None),
                        dispatch_key=(
                            getattr(args, "story_id", None)
                            or getattr(args, "issue", None)
                            or args.task
                        ),
                        scope_paths=getattr(args, "scope_paths", []),
                        requested_model=getattr(args, "model", None),
                        review_fallback_enabled=not getattr(args, "dry_run", False),
                    )
                    local_pilot_receipt = take_local_pilot_receipt()
                finally:
                    db.close()
            else:
                local_pilot_receipt = None
            if (
                dispatch_model and args.agent and requested_harness in (None, "auto")
                and not local_pilot_receipt
            ):
                from synlynk.models import valid_harness_model_ids

                if dispatch_model not in valid_harness_model_ids(args.agent):
                    print(
                        f"  Model '{dispatch_model}' is unavailable for '{args.agent}'; "
                        "resolving a model for the selected harness."
                    )
                    dispatch_model = None
            if _effective_task_type == "review" and not getattr(args, "task_type", None):
                print(
                    "  info: inferred task_type=review from task text "
                    "(pass --task-type explicitly to override)"
                )
            _explicit_gh_write_target_kind = getattr(args, "gh_write_target_kind", None)
            _resolved_gh_write_target_kind = _explicit_gh_write_target_kind or (
                "pr" if _effective_task_type == "review" or _task_opens_pr(args.task) else "issue"
            )

            print(
                f"→ {args.role}/{args.agent}, worktree {defaults['worktree']}, "
                f"permissions {defaults['permission_profile']}"
            )

            if getattr(args, "dry_run", False):
                from synlynk.dispatch import take_routing_fallback
                take_routing_fallback(None)
                from synlynk.dispatch import take_local_pilot_receipt
                take_local_pilot_receipt()
                if not args.task or not args.task.strip():
                    raise ValueError(
                        "--task is empty or whitespace-only; refusing to dispatch (see #720)"
                    )
                from synlynk.dispatch import _render_dispatch_preview
                from synlynk.story_provisioning import validate_explicit_story_id

                if args.story_id is not None and (
                    not args.create_story or args.story_id.startswith("gh:#")
                ):
                    from synlynk.dispatch import _open_read_only_db

                    dry_db = None
                    should_close = False
                    try:
                        dry_db, should_close = _open_read_only_db()
                    except Exception:
                        import sqlite3 as _sqlite3

                        dry_db = _sqlite3.connect(":memory:")
                        dry_db.execute("CREATE TABLE stories (story_id TEXT PRIMARY KEY)")
                        should_close = True
                    try:
                        validate_explicit_story_id(args.story_id, db_conn=dry_db)
                    finally:
                        if should_close and dry_db is not None:
                            dry_db.close()

                context_mode = getattr(args, "context_mode", "task")
                preview = _render_dispatch_preview(
                    args.agent or (known_agents[0] if not resolved_agent_id else None),
                    args.task, context_mode,
                    agent_id=resolved_agent_id,
                    story_id=getattr(args, "story_id", None),
                    force_agent=(
                        getattr(args, "force_agent", False)
                        or bool(getattr(args, "local_pilot_class", None))
                    ),
                    requires_gh_write=_effective_requires_gh_write,
                    static_baseline=getattr(args, "static_baseline", False),
                    task_type=_effective_task_type,
                    role=getattr(args, "role", None),
                )
                print()
                print(f"agent:        {preview['agent']}")
                print(f"task ({preview['task_len']} chars):")
                print(f"  {preview['task']}")
                print(f"task_sha256:  {preview['task_sha256']}")
                print(f"context_mode: {preview['context_mode']}")
                if preview["context_digest"] is not None:
                    print(
                        f"context.md:   sha256={preview['context_digest']}  "
                        f"({preview['context_bytes']:,} bytes)"
                    )
                requires_gh_write = preview["requires_gh_write"]
                print(f"capabilities: requires_gh_write={'true' if requires_gh_write else 'false'}")
                print(f"capabilities: gh_write_target_kind={_resolved_gh_write_target_kind}")
                if preview.get("governed_prerequisite") == "required":
                    print("governance:   GOVERNS requires --story <id> before live execution (off in --dry-run)")
                elif getattr(args, "story_id", None):
                    print(f"governance:   GOVERNS satisfied by --story {args.story_id}")
                print()
                print("(dry run — no job, worktree, or cost entry created)")
                return

            job = dispatch_agent(args.agent or known_agents[0], args.task, story_id=args.story_id,
                                 **({"pass_env": pass_env} if pass_env else {}),
                                 create_story=args.create_story,
                                 agent_id=resolved_agent_id,
                                 force_agent=(
                                     getattr(args, "force_agent", False)
                                     or bool(getattr(args, "local_pilot_class", None))
                                 ),
                                 allow_reroute=getattr(args, "allow_reroute", False),
                                 static_baseline=getattr(args, "static_baseline", False),
                                 requires_gh_write=_effective_requires_gh_write,
                                 task_type=_effective_task_type,
                                 task_type_explicit=bool(getattr(args, "task_type", None)),
                                 model_tier=getattr(args, "model_tier", None),
                                 model=dispatch_model,
                                 effort=getattr(args, "effort", None),
                                 task_domain=getattr(args, "task_domain", None),
                                 criticality=getattr(args, "criticality", 1.0),
                                 gh_write_target_kind=_resolved_gh_write_target_kind,
                                 gh_write_expect=getattr(args, "gh_write_expect", None),
                                 requires=getattr(args, "requires", []),
                                 context_mode=getattr(args, "context_mode", "task"),
                                 full_context=getattr(args, "full_context", False),
                                 skip_preflight=getattr(args, "skip_preflight", False),
                                 override_wip=getattr(args, "override_wip", None),
                                 skip_permissions=getattr(args, "skip_permissions", False),
                                 container_image=getattr(args, "container_image", None),
                                 base=getattr(args, "base", None),
                                 grants=getattr(args, "grant", []),
                                 revokes=getattr(args, "revoke", []),
                                 issue=getattr(args, "issue", None),
                                 scope_paths=getattr(args, "scope_paths", []),
                                 session_id=getattr(args, "session_id", None),
                                 role=getattr(args, "role", None),
                                 local_pilot_receipt=local_pilot_receipt,
                                 local_pilot_requested=bool(
                                     getattr(args, "local_pilot_class", None)
                                 ),
                                 override=getattr(args, "override_claim", False))
            if isinstance(job, dict) and job.get("status") == "blocked" and not job.get("pid"):
                print(f"Error: {job.get('reason')}")
                remediation = job.get("remediation")
                if remediation:
                    print(f"  {remediation}")
                sys.exit(1)
            # Keep caller-supplied flags separate from harness-generated flags.
            # This is the baseline metric needed before the surface changes.
            from synlynk.baseline import dispatch_invocation_event
            from synlynk.sentinel import log_telemetry_event
            job_ref = job.get("id") or job.get("job_id")
            log_telemetry_event(dispatch_invocation_event(
                cli_tokens,
                args.agent or known_agents[0],
                job_ref if isinstance(job, dict) else None,
            ))
            if job.get("deferred"):
                reason = job.get("reason") or "capacity"
                print(f"  [{job_ref}] queued for retry (deferred: {reason})")
                return
            if not job_ref:
                raise ValueError("dispatch returned neither a job id nor a job_id")
            print(f"  {_GREEN}▶{_RESET} [{job_ref}] {job.get('agent', args.agent or known_agents[0])} dispatched  PID {job['pid']}")
            print(f"  Log:  {_CYAN}synlynk logs --job {job_ref}{_RESET}")
            if job.get("fence"):
                from synlynk.fencing import render_task_fence

                print(render_task_fence(job["fence"]))
        except (ValueError, RuntimeError) as e:
            print(f"Error: {e}")
            sys.exit(1)
    elif args.command == "agent":
        from synlynk import agent_cli
        if args.agent_action == "init":
            agent_cli.cmd_agent_init(args.role)
        elif args.agent_action == "list":
            agent_cli.cmd_agent_list()
        elif args.agent_action == "show":
            agent_cli.cmd_agent_show(args.id_or_alias)
        elif args.agent_action == "edit":
            agent_cli.cmd_agent_edit(args.id_or_alias, args.charter)
        elif args.agent_action == "sync-routing":
            agent_cli.cmd_agent_sync_routing(args.id_or_alias)
        elif args.agent_action == "disable":
            agent_cli.cmd_agent_disable(args.id_or_alias)
        elif args.agent_action == "activate":
            from synlynk.role_activation import activate_role
            import getpass

            agent_id = activate_role(args.role, actor=getpass.getuser(), actor_type="human")
            print(f"  activated role '{agent_id}' as a dispatchable agent")
            print(f"  provision its GitHub App identity with: synlynk identity init --role {agent_id}")
        elif args.agent_action == "deprecate":
            import getpass
            from synlynk.team import cmd_identity_revoke
            cmd_identity_revoke(args.role, actor=getpass.getuser())
            print(f"  deprecated role '{args.role}'")
        else:
            help_parsers.get("agent", parser).print_help()
    elif args.command == "backfill-capability-ratings":
        cmd_backfill_capability_ratings()
    elif args.command == "shadow-review":
        from synlynk.shadow_review import (
            cmd_shadow_review_report,
            cmd_shadow_review_resolve,
            cmd_shadow_review_run,
        )
        action = getattr(args, "shadow_review_action", None)
        if action == "run":
            raise SystemExit(cmd_shadow_review_run(
                args.pr, job_estimate=args.job_estimate, force_harness=args.force_harness))
        elif action == "resolve":
            raise SystemExit(cmd_shadow_review_resolve(
                args.pr, verdict=getattr(args, "verdict", None),
                reviewer=getattr(args, "reviewer", None),
                head_sha=getattr(args, "head_sha", None)))
        elif action == "report":
            raise SystemExit(cmd_shadow_review_report())
        else:
            parser.parse_args(["shadow-review", "--help"])
    elif args.command == "charters":
        if getattr(args, "charters_action", None) == "adapt":
            cmd_charters_adapt(threshold=args.threshold, dry_run=not args.write_proposals)
        else:
            parser.parse_args(["charters", "--help"])
    elif args.command == "charter":
        if getattr(args, "charter_action", None) == "migrate":
            from synlynk.charter_migrate import cmd_charter_migrate
            result = cmd_charter_migrate(
                role=args.role, apply=args.apply, charters_dir=os.path.join(os.getcwd(), ".synlynk", "charters")
            )
            print(f"role={result['role']} applied={result['applied']}")
            if not result["applied"]:
                print("(dry-run — pass --apply to write the v3 YAML file)")
        else:
            parser.parse_args(["charter", "--help"])
    elif args.command == "jobs":
        if getattr(args, "jobs_cmd", None) == "handoff":
            _warn_deprecated_harness_flag(cli_tokens)
            cmd_jobs_handoff(args.job_id, to_agent=getattr(args, "to_agent", None))
        elif getattr(args, "jobs_cmd", None) == "reap":
            raise SystemExit(
                cmd_jobs_reap(
                    apply=getattr(args, "apply", False),
                    all_projects=getattr(args, "all_projects", False),
                )
            )
        elif getattr(args, "jobs_cmd", None) == "reconcile":
            from synlynk.jobs import cmd_jobs_reconcile_truth
            raise SystemExit(cmd_jobs_reconcile_truth(args.job_id, getattr(args, "evidence_json", None)))
        elif getattr(args, "jobs_cmd", None) == "cleanup-resolve":
            from synlynk.jobs import cmd_jobs_cleanup_resolve
            raise SystemExit(cmd_jobs_cleanup_resolve(
                args.job_id,
                accept_risk=getattr(args, "accept_risk", False),
                reason=getattr(args, "reason", None),
            ))
        elif getattr(args, "jobs_cmd", None) == "label-eval":
            from synlynk.db import _get_db
            from synlynk.label_eval import cmd_jobs_label_eval
            label_conn = _get_db()
            try:
                raise SystemExit(cmd_jobs_label_eval(label_conn, os.getcwd()))
            finally:
                label_conn.close()
        else:
            cmd_jobs(all_jobs=getattr(args, "all_jobs", False),
                     watch=getattr(args, "watch", False),
                     summary=getattr(args, "summary", None),
                     stalled=getattr(args, "stalled", False),
                     json_output=getattr(args, "json_output", False),
                     verify=getattr(args, "verify", False))
    elif args.command == "eval":
        eval_cmd = getattr(args, "eval_cmd", None)
        if eval_cmd == "labels":
            from synlynk.db import _get_db
            from synlynk.label_eval import cmd_eval_labels
            eval_conn = _get_db()
            try:
                raise SystemExit(cmd_eval_labels(
                    eval_conn, os.getcwd(),
                    window=getattr(args, "window", "7d"),
                    record=getattr(args, "record", False),
                    json_output=getattr(args, "json_output", False),
                ))
            finally:
                eval_conn.close()
        if eval_cmd in {"collect", "report", "promotion", "health"}:
            from synlynk import _get_db
            from synlynk.evals.cli import (
                cmd_eval_collect,
                cmd_eval_health,
                cmd_eval_promotion,
                cmd_eval_report,
            )

            eval_conn = _get_db()
            try:
                json_out = getattr(args, "json_output", False)
                if eval_cmd == "collect":
                    rc = cmd_eval_collect(eval_conn, json_output=json_out)
                elif eval_cmd == "report":
                    rc = cmd_eval_report(
                        eval_conn,
                        story_id=getattr(args, "story_id", None),
                        window=getattr(args, "window", "28d"),
                        json_output=json_out,
                    )
                elif eval_cmd == "promotion":
                    rc = cmd_eval_promotion(
                        eval_conn,
                        gate=getattr(args, "gate", None),
                        role=getattr(args, "role", None),
                        window=getattr(args, "window", None),
                        json_output=json_out,
                    )
                else:
                    rc = cmd_eval_health(eval_conn, json_output=json_out)
                if rc:
                    raise SystemExit(rc)
                return
            finally:
                eval_conn.close()
        parser.parse_args(["eval", "--help"])
    elif args.command == "relay":
        action = getattr(args, "relay_action", None)
        if action == "start":
            if args.hub and args.daemon:
                parser.error("--hub does not support --daemon; run the bridge in the foreground")
            if not args.hub and (args.device_id or args.config_dir or args.hub_url or args.credential_file or args.workspace_id):
                parser.error("Hub credential and configuration options require --hub")
            if args.hub:
                from synlynk.relay_hub import run_hub_relay
                run_hub_relay(args)
                return
            if getattr(args, "daemon", False):
                from synlynk.relay import RelayServer
                from synlynk.daemon import _daemonize_via_reexec, _daemon_state_path
                _daemonize_via_reexec("synlynk.relay._relay_child_main", _daemon_state_path("relay.log"))
                print(f"relay started in background on port {args.port}")
            else:
                from synlynk.relay import RelayServer
                RelayServer(port=args.port).start(background=False)
        elif action in ("hub", "device", "subscribe", "unsubscribe"):
            from synlynk import relay_hub
            subaction = getattr(args, f"relay_{action}_action", None)
            if action in ("hub", "device") and subaction is None:
                help_parsers[f"relay_{action}"].print_help()
            else:
                suffix = f"{action}_{subaction}" if subaction else action
                getattr(relay_hub, f"cmd_relay_{suffix}")(args)
        elif action == "status":
            from synlynk.relay import cmd_relay_status
            cmd_relay_status(args)
        elif action == "send":
            from synlynk.relay import cmd_relay_send
            cmd_relay_send(args)
        elif action == "tail":
            from synlynk.relay import cmd_relay_tail
            cmd_relay_tail(args)
        elif action == "broadcast":
            cmd_relay_broadcast(
                kind=getattr(args, "kind", "message"),
                body=args.body,
                relay_url=getattr(args, "relay_url", None),
            )
        elif action == "peer":
            peer_action = getattr(args, "relay_peer_action", None)
            if peer_action == "add":
                from synlynk.relay import cmd_relay_peer_add
                cmd_relay_peer_add(args)
            elif peer_action == "list":
                from synlynk.relay import cmd_relay_peer_list
                cmd_relay_peer_list(args)
            else:
                relay_peer_p.print_help()
        else:
            relay_parser.print_help()
    elif args.command == "logs":
        cmd_logs(args.job_id, tail=getattr(args, "tail", 50))
    elif args.command == "shell":
        cmd_shell(story_id=getattr(args, "story_id", None))
    elif args.command == "open":
        cmd_launch(args.agent, story_id=getattr(args, "story_id", None))
    elif args.command == "launch":
        from synlynk.wizard import _require_launch_tty

        if not (args.dry_run or args.list_mode) and not _require_launch_tty():
            return 1
        cmd_launch_ftue(
            dry_run=getattr(args, "dry_run", False),
            list_mode=getattr(args, "list_mode", False),
        )
    elif args.command == "run":
        action = getattr(args, "run_action", None)
        if action == "--trio":
            cmd_run_trio(args.task, story_id=getattr(args, "story_id", None))
        elif (
            getattr(args, "unattended", False)
            or getattr(args, "dag_view", False)
            or getattr(args, "milestone", None)
        ):
            from synlynk.launch_dag import cmd_run_dag
            cmd_run_dag(
                milestone=getattr(args, "milestone", None),
                unattended=(
                    getattr(args, "unattended", False)
                    or getattr(args, "milestone", None) is not None
                ),
                dag_view=getattr(args, "dag_view", False),
                dry_run=getattr(args, "dry_run", False),
                max_parallel=getattr(args, "max_parallel", 4),
            )
        else:
            run_parser.print_help()
    elif args.command == "story":
        if args.story_action == "create":
            try:
                cmd_story_create(
                    args.title,
                    args.engg_domain,
                    args.org_domain,
                    args.phase,
                    org_domain_tags=getattr(args, "org_domain_tags", []),
                    estimated_tokens=getattr(args, "estimated_tokens", None),
                    stack_tags=getattr(args, "stack_tags", None),
                    discipline=getattr(args, "discipline", None),
                    role=getattr(args, "role", None),
                    stage=getattr(args, "stage", None),
                    allow_terminal=getattr(args, "override", False),
                )
            except (ValueError, RuntimeError) as e:
                print(f"Error: {e}")
                sys.exit(1)
        elif args.story_action == "list":
            cmd_story_list()
        elif args.story_action == "ready":
            cmd_story_ready(args.story_id, all_stories=getattr(args, "all_stories", False))
        elif args.story_action == "draft":
            cmd_story_draft(args.story_id)
        elif args.story_action == "done":
            cmd_story_done(args.story_id)
        elif args.story_action == "reclaim":
            from synlynk.jobs import cmd_story_reclaim
            cmd_story_reclaim(max_age_minutes=getattr(args, "max_age", 30), dry_run=getattr(args, "dry_run", False))
        elif args.story_action == "claim":
            from synlynk.jobs import cmd_story_claim
            sys.exit(cmd_story_claim(
                args.story_id,
                harness=getattr(args, "harness", None),
                duration_seconds=getattr(args, "duration", 2700),
                override=getattr(args, "override", False),
            ))
        elif args.story_action == "update":
            sys.exit(cmd_story_update(
                args.story_id,
                status=getattr(args, "status", None),
                stage=getattr(args, "stage", None),
                title=getattr(args, "title", None),
                role=getattr(args, "role", None),
                phase=getattr(args, "phase", None),
                umbrella=getattr(args, "umbrella", None),
                override=getattr(args, "override", False),
                harness=getattr(args, "harness", None),
            ) or 0)
        elif args.story_action == "depend":
            from synlynk.db import cmd_story_depend
            sys.exit(cmd_story_depend(
                args.story_id,
                args.depends_on_story_id,
            ))
        elif args.story_action == "reconcile":
            from synlynk.story_reconcile import format_reconcile_report, reconcile_stories

            report = reconcile_stories(apply=getattr(args, "apply", False))
            print(format_reconcile_report(report))
            if report.failed:
                sys.exit(1)
        elif args.story_action == "sync":
            from synlynk.db import _generate_todo_md
            _generate_todo_md()
            print("Rendered todo.md from state.db")
    elif args.command == "pm" and args.pm_command == "sweep":
        from synlynk.pm_agent import cmd_pm_sweep

        cmd_pm_sweep(dry_run=args.dry_run, radar=args.radar,
                     story_id=args.story, estimate_usd=args.estimate_usd)
    elif args.command == "pm" and args.pm_command == "wake":
        from synlynk.pm_agent import cmd_pm_wake

        cmd_pm_wake()
    elif args.command == "tpm" and args.tpm_command == "sweep":
        from synlynk.tpm_sweep import archive_superseded_stories, preview_patch_slot, run_sweep_pass

        if args.dry_run and args.archive_stories is None:
            parser.error("--dry-run requires --archive-stories")
        if args.patch_slot is not None:
            if any(number <= 0 for number in args.patch_slot):
                parser.error("--patch-slot requires positive issue numbers")
            mode = "observe" if args.observe_patch_slot else "dry_run"
            slot = preview_patch_slot(args.patch_slot, mode=mode)
            if slot is None:
                print("Patch slot unavailable. VERSION must contain a stable X.Y.Z version.")
            else:
                issues = ", ".join(f"#{number}" for number in slot["issue_numbers"])
                print(f"Patch slot ({mode}): {slot['release_version']} for {issues}")
            return
        if args.observe_patch_slot:
            parser.error("--observe-patch-slot requires --patch-slot")
        if args.archive_stories is not None:
            try:
                archived = archive_superseded_stories(ids=args.archive_stories, dry_run=args.dry_run)
            except ValueError as exc:
                parser.error(str(exc))
            action = "Would archive" if args.dry_run else "Archived"
            print(f"{action}: {', '.join(archived) or 'none'}")
            return
        summary = run_sweep_pass(assignee=args.assignee)
        print(
            f"sweep pass: {summary['advanced']} advanced, "
            f"{summary['parked']} parked, {summary['failed']} failed"
        )
        for failure in summary.get("failure_reasons", []):
            print(f"  failed {failure['story_id']}: {failure['reason']}")
    elif args.command == "tpm" and args.tpm_command == "wake":
        from synlynk.tpm_sweep import run_tpm_wake_cycle

        run_tpm_wake_cycle()
    elif args.command == "score":
        if args.score_action == "add":
            cmd_score_add(args.story_id, args.rating, note=args.note, rework=args.rework)
        elif args.score_action == "list":
            cmd_score_list(engg=args.engg, org=args.org, industry=args.industry)
        elif args.score_action == "attest":
            cmd_score_attest(args.story_id, args.model)
    elif args.command == "cost":
        if args.cost_action == "log":
            _warn_deprecated_harness_flag(cli_tokens)
            cmd_cost_log(
                args.harness,
                args.tokens_in,
                args.tokens_out,
                story_id=args.story_id,
                task_type=args.task_type,
                job_id=args.job_id,
                pr=args.pr,
                note=args.note,
                model=args.model,
                role=args.role,
            )
        elif args.cost_action == "true-up":
            from synlynk.costs import cmd_cost_true_up
            cmd_cost_true_up(month=args.month, harness=args.harness)
        elif args.cost_action == "billing":
            from synlynk.costs import cmd_cost_billing
            cmd_cost_billing(args)
        elif args.cost_action == "audit":
            from synlynk.cost_audit import (
                cmd_cost_audit_correct, cmd_cost_audit_import,
                cmd_cost_audit_reconcile, cmd_cost_audit_report, cmd_cost_audit_repair_muse,
            )
            if args.cost_audit_action == "reconcile":
                print(json.dumps(cmd_cost_audit_reconcile(), indent=2, sort_keys=True))
            elif args.cost_audit_action == "import":
                result = cmd_cost_audit_import(args.path, args.provider, args.account)
                print(json.dumps(result, indent=2, sort_keys=True))
            elif args.cost_audit_action == "report":
                cmd_cost_audit_report()
            elif args.cost_audit_action == "repair-muse":
                print(json.dumps(cmd_cost_audit_repair_muse(apply=args.apply), indent=2, sort_keys=True))
            elif args.cost_audit_action == "correct":
                result = cmd_cost_audit_correct(
                    args.source_kind, args.account, args.record_id,
                    args.replacement, args.reason, apply=args.apply,
                )
        elif args.cost_action == "reprice":
            from synlynk import _get_db
            import synlynk.native_backfill as nb
            conn = _get_db()
            plan = nb.plan_reprice(conn) if args.dry_run else nb.apply_reprice(conn)
            total = sum(c.new_cost for c in plan.changes)
            verb = "Would reprice" if args.dry_run else "Repriced"
            print(f"{verb} {len(plan.changes)} rows (${total:,.2f} API-equivalent); {len(plan.skipped)} skipped (no rate)")
            for s in plan.skipped[:10]:
                print(f"  skipped row {s.row_id}: {s.model}")
            return 0
        elif args.cost_action == "session":
            from synlynk import _get_db
            import synlynk.native_capture as nc
            conn = _get_db()
            session_id = args.session_id
            if session_id is None:
                row = conn.execute(
                    "SELECT session_id FROM native_capture_cursor ORDER BY updated_at DESC LIMIT 1"
                ).fetchone()
                session_id = row[0] if row else None
            line = nc.session_cost_line(conn, session_id) if session_id is not None else None
            if line is None:
                print("no captured session")
                return 1
            print(line)
            return 0
        elif args.cost_action == "capture-session":
            from synlynk import _get_db
            import synlynk.native_capture as nc
            conn = _get_db()
            if args.pending and args.session_id:
                print("error: --pending cannot be combined with --session", file=sys.stderr)
                return 1
            if args.pending:
                summary = nc.sweep(conn, projects_dir=args.projects_dir)
                print(f"Captured {summary['captured']} sessions ({summary['skipped_dispatch']} dispatch skipped, {summary['errors']} errors)")
                return 0
            if not args.session_id:
                print("error: --session required unless --pending is set", file=sys.stderr)
                return 1
            t_path = args.transcript
            if not t_path:
                from pathlib import Path
                import glob
                matches = glob.glob(os.path.expanduser(f"~/.claude/projects/*/{args.session_id}.jsonl"))
                if len(matches) == 1:
                    t_path = matches[0]
                elif not matches:
                    print(f"error: transcript not found for session {args.session_id}", file=sys.stderr)
                    return 1
                else:
                    print(f"error: multiple transcripts found for session {args.session_id}: {matches}", file=sys.stderr)
                    return 1
            try:
                res = nc.capture(conn, args.session_id, t_path, final=args.final)
                print(f"Captured {res['records']} records for session {args.session_id}")
                return 0
            except nc.TranscriptMissingError:
                print(f"error: transcript not found: {t_path}", file=sys.stderr)
                return 1
            except Exception as e:
                print(f"error: capture failed: {e}", file=sys.stderr)
                return 1
        elif args.cost_action == "link-session":
            from synlynk import _get_db
            import synlynk.native_capture as nc
            conn = _get_db()
            nc.link_session(conn, args.session_id, args.pr, role=args.role)
            print(f"Linked session {args.session_id} to PR #{args.pr} as {args.role}")
            return 0
        elif args.cost_action == "backfill-native":
            from synlynk import _get_db
            import synlynk.native_backfill as nb
            conn = _get_db()
            views = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='view'")}
            if "cost_entries_effective" not in views:
                print("error: cost_entries_effective view not found; run migrations first", file=sys.stderr)
                return 1
            if args.apply:
                applied = nb.apply_backfill(conn)
                print(f"Applied backfill to {len(applied)} rows.")
                for c in applied:
                    new = "superseded_by_transcript" if c.action == "supersede" else "unverified_estimate"
                    print(f"  row {c.row_id} ({c.session_date}): {c.old_basis} -> {new}")
                print("Reminder: run 'git diff --numstat origin/main' before committing any regenerated costs.md.")
                return 0
            else:
                plan = nb.plan_backfill(conn)
                print(f"Planned backfill changes ({len(plan)} rows):")
                for c in plan:
                    new = "superseded_by_transcript" if c.action == "supersede" else "unverified_estimate"
                    print(f"  row {c.row_id} ({c.session_date}): {c.old_basis} -> {new}")
                print("Dry-run only. Pass --apply to execute.")
                return 0
    elif args.command == "epic":
        from synlynk.epic import cmd_epic_open, cmd_epic_rollup
        if args.epic_action == "open":
            sys.exit(cmd_epic_open(args.name))
        elif args.epic_action == "rollup":
            sys.exit(cmd_epic_rollup(args.name))
        else:
            parser.print_help()
            sys.exit(1)
    elif args.command == "roadmap":
        if args.roadmap_action == "add":
            try:
                cmd_roadmap_add(
                    args.version,
                    title=args.title,
                    status=args.status,
                    target_date=args.target_date,
                    release_anchor=args.release_anchor,
                    notes=args.notes,
                    phase_title=args.phase_title,
                    priority=args.priority,
                    story_id=args.story_id,
                    goal_id=args.goal_id,
                    role=args.role,
                )
            except ValueError as e:
                print(f"Error: {e}")
                sys.exit(1)
        elif args.roadmap_action in ("update", "reassign"):
            if getattr(args, "goal_id", None) is not None:
                from synlynk.db import cmd_goal_move
                try:
                    cmd_goal_move(
                        args.goal_id, args.target_arc,
                        getattr(args, "reason", None) or getattr(args, "notes", None) or "",
                        role=args.role,
                    )
                except (ValueError, RuntimeError) as e:
                    print(f"Error: {e}")
                    sys.exit(1)
                return 0
            try:
                cmd_roadmap_update(
                    phase_id=args.phase_id,
                    arc=args.arc,
                    phase_title=args.phase_title,
                    target_arc=args.target_arc,
                    release_anchor=args.release_anchor,
                    title=args.title,
                    status=args.status,
                    priority=args.priority,
                    story_id=args.story_id,
                    notes=args.notes,
                    role=args.role,
                )
            except ValueError as e:
                print(f"Error: {e}")
                sys.exit(1)
        elif args.roadmap_action == "render":
            from synlynk.db import _generate_roadmap_md
            _generate_roadmap_md()
            print("Rendered roadmap.md from state.db")
        elif args.roadmap_action == "check":
            sys.exit(cmd_roadmap_check())
        elif args.roadmap_action == "drop":
            from synlynk.db import cmd_roadmap_drop
            try:
                result = cmd_roadmap_drop(args.arc, args.reason, dry_run=args.dry_run, role=args.role)
            except (ValueError, RuntimeError) as exc:
                print(f"Error: {exc}", file=sys.stderr)
                sys.exit(1)
            print("Roadmap drop preview complete." if args.dry_run else "Roadmap arc dropped.")
            sys.exit(result)
    elif args.command == "proposal":
        if not getattr(args, "proposal_action", None):
            print("Error: proposal requires a verb: " + ", ".join(PROPOSAL_VERBS), file=sys.stderr)
            sys.exit(PROPOSAL_ERROR_EXIT)
        sys.exit(cmd_proposal(
            args.proposal_action,
            role=getattr(args, "role", "pm"),
            ticket_id=getattr(args, "ticket_id", None),
            story_id=getattr(args, "story_id", None),
            instructions=getattr(args, "instructions", "") or "",
            ordered_story_ids=getattr(args, "ordered_story_ids", None),
            as_json=getattr(args, "json", False),
        ))
    elif args.command == "edition":
        from synlynk.editions import cmd_edition_set, cmd_edition_show
        if args.edition_action == "set":
            sys.exit(cmd_edition_set(args.tier))
        else:
            sys.exit(cmd_edition_show())
    elif args.command == "ibpd":
        from synlynk.ibpd import (
            cmd_ibpd_status,
            cmd_ibpd_tiers,
            cmd_ibpd_quote,
        )
        if args.ibpd_action == "tiers":
            sys.exit(cmd_ibpd_tiers(as_json=getattr(args, "json", False)))
        elif args.ibpd_action == "quote":
            sys.exit(cmd_ibpd_quote(
                tier_id=getattr(args, "tier", 1),
                repo_path=getattr(args, "repo", "."),
                stories_count=getattr(args, "stories", 1),
                as_json=getattr(args, "json", False),
            ))
        else:
            sys.exit(cmd_ibpd_status(as_json=getattr(args, "json", False)))
    elif args.command == "backlog":
        if args.backlog_action == "capture":
            from synlynk.backlog import stage_discovered_work
            res = stage_discovered_work(
                title=args.title,
                description=args.description,
                role=args.role,
                stage=args.stage,
                source_type=args.source_type,
                source_ref=args.source_ref,
                priority=args.priority,
                sync_gh=args.sync_gh,
                parent_issue=args.parent_issue,
            )
            if res.get("staged"):
                print(f"✓ Staged backlog item {res['story_id']}: '{res['title']}' (stage: {res['stage']}, role: {res['role']})")
                if res.get("gh_issue"):
                    print(f"  GitHub issue #{res['gh_issue']} created")
            else:
                print(f"  ⚠ Did not stage item: {res.get('reason')} (fingerprint: {res.get('fingerprint', '')})")
        elif args.backlog_action == "list":
            from synlynk.backlog import list_staged_backlog
            items = list_staged_backlog(stage=args.stage, unfiled_only=args.unfiled)
            if not items:
                print("No staged backlog items found.")
            else:
                print(f"{'STORY ID':<16} {'STAGE':<10} {'ROLE':<8} {'ISSUE':<8} {'TITLE'}")
                print("─" * 70)
                for it in items:
                    gh = f"#{it['gh_issue']}" if it.get("gh_issue") else "—"
                    print(f"{it['story_id']:<16} {it['stage']:<10} {it['role']:<8} {gh:<8} {it['title']}")
        elif args.backlog_action == "sync":
            from synlynk.backlog import sync_backlog_to_github
            synced = sync_backlog_to_github(dry_run=args.dry_run, parent_issue=args.parent_issue, stage=args.stage)
            if not synced:
                print("No unfiled backlog items to sync.")
            else:
                for it in synced:
                    action = it.get("action", "")
                    if action == "created_issue":
                        print(f"✓ Created issue #{it['gh_issue']} for {it['story_id']}: '{it['title']}'")
                    elif action == "dry_run_sync":
                        print(f"[dry-run] Would create issue for {it['story_id']}: '{it['title']}' (stage: {it['stage']}, role: {it['role']})")
                    else:
                        print(f"✗ Failed to sync {it['story_id']}: '{it['title']}'")
        elif args.backlog_action == "ingest":
            from synlynk.backlog import ingest_backlog
            res = ingest_backlog(
                sync_github=getattr(args, "sync_github", False),
                limit=getattr(args, "limit", 100),
            )
            print(f"✓ Ingested {res['ingested']} backlog items ({res['fetched']} fetched, {res['duplicates']} duplicates skipped).")
            for item in res.get("items", []):
                print(f"  - {item['item_id']}: goal {item.get('goal_id') or 'ungoverned'}")
        elif args.backlog_action == "triage":
            from synlynk.backlog import triage_backlog
            triaged = triage_backlog(auto_promote=getattr(args, "auto_promote", False))
            if not triaged:
                print("No pending backlog items to triage.")
            else:
                print(f"✓ Triaged {len(triaged)} backlog items:")
                for item in triaged:
                    print(f"  - [{item.get('role', 'dev')}] {item.get('title')} (Tier {item.get('complexity_tier', 2)}, Goal: {item.get('goal_id', 'none')})")
        elif args.backlog_action == "auto-promote":
            from synlynk.backlog import auto_promote_backlog
            promoted = auto_promote_backlog(min_tier=getattr(args, "min_tier", 1))
            if not promoted:
                print("No backlog items eligible for auto-promotion.")
            else:
                print(f"✓ Promoted {len(promoted)} backlog items to ready stories:")
                for story in promoted:
                    print(f"  - {story.get('story_id')}: '{story.get('title')}' (role: {story.get('role')}, stage: {story.get('governs_stage')})")
    elif args.command == "policy" and args.policy_command == "show":
        sys.exit(cmd_policy_show())
    elif args.command == "policy" and args.policy_command == "check-merge":
        sys.exit(cmd_policy_check_merge(role=args.role))
    elif args.command == "policy" and args.policy_command == "sync-branch-protection":
        sys.exit(cmd_policy_sync_branch_protection(dry_run=args.dry_run))
    elif args.command == "policy" and args.policy_command == "gate-status":
        sys.exit(cmd_policy_gate_status())
    elif args.command == "credit":
        if args.credit_action == "grant":
            _warn_deprecated_harness_flag(cli_tokens)
            cmd_credit_grant(
                agent=args.harness,
                amount=args.amount,
                expires=args.expires,
                note=args.note,
            )
    elif args.command == "quota":
        action = getattr(args, "quota_action", None)
        if action == "advisory":
            from synlynk.advisory import (
                get_utilization_advisory,
                format_advisory_text,
                export_advisory_json,
            )
            adv = get_utilization_advisory()
            if getattr(args, "json_output", False):
                print(export_advisory_json(adv))
            else:
                print(format_advisory_text(adv))
        elif action == "federated":
            from synlynk.quota_capture import cmd_quota_federated
            cmd_quota_federated(json_output=getattr(args, "json_output", False))
        elif action == "calibrate":
            from synlynk.quota import calibrate_and_update_quota
            cal = calibrate_and_update_quota(
                harness=args.harness,
                window=args.window,
                p1_pct=args.p1,
                p2_pct=args.p2,
                delta_tokens=args.tokens,
                track=getattr(args, "track", "default") or "default",
            )
            if getattr(args, "json_output", False):
                print(json.dumps(cal, indent=2))
            else:
                if cal.get("valid"):
                    print(
                        f"✓ Calibrated {args.harness} ({args.window}, track={getattr(args, 'track', 'default')}): "
                        f"ceiling = {cal['calculated_ceiling']:,} tokens "
                        f"(delta: {cal['delta_tokens']:,} tokens across {cal['delta_pct']}%)"
                    )
                else:
                    print(f"✗ Calibration failed: {cal.get('reason', 'invalid delta')}")
        elif getattr(args, "tpm_view", False):
            from synlynk.quota import cmd_quota_tpm_view
            cmd_quota_tpm_view()
        else:
            _warn_deprecated_harness_flag(cli_tokens)
            from synlynk.quota import cmd_quota
            cmd_quota(
                agent=getattr(args, "harness", None),
                json_output=getattr(args, "json_output", False),
            )
    elif args.command == "schedule":
        cmd_schedule(execute=args.execute, max_stories=args.max_stories)
    elif args.command == "pr":
        if args.pr_action == "check":
            cmd_pr_check(
                pr_number=getattr(args, "pr_number", None),
                impact_attested=getattr(args, "impact_attested", False),
            )
        elif args.pr_action == "merge":
            from synlynk.pr_merge import cmd_pr_merge
            raise SystemExit(cmd_pr_merge(args.pr_number, args.head_sha))
        elif args.pr_action == "gate-status":
            from synlynk.qa_gate import cmd_pr_gate_status
            cmd_pr_gate_status()
        elif args.pr_action == "stale":
            from synlynk.pr_staleness import cmd_pr_stale
            return cmd_pr_stale(dry_run=args.dry_run)
    elif args.command == "provenance":
        if getattr(args, "provenance_action", None) == "attest":
            from synlynk.provenance import cmd_provenance_attest
            raise SystemExit(cmd_provenance_attest(
                args.job_id, args.role, args.task_type, args.reason, args.confirm,
            ))
    elif args.command == "capability":
        if args.capability_action == "sweep":
            cmd_capability_sweep(
                cost_cap_override=getattr(args, "cost_cap", None),
                harness=getattr(args, "harness", None),
                story_id=args.story,
            )
        elif args.capability_action == "regen":
            from synlynk.capability_regen import cmd_capability_regen
            cmd_capability_regen(dry_run=getattr(args, "dry_run", False))
        elif args.capability_action == "report":

            from synlynk.capability_report import cmd_capability_report
            cmd_capability_report(
                as_json=getattr(args, "as_json", False),
                apply=getattr(args, "apply", False),
            )
        elif args.capability_action == "backfill":
            from synlynk.capability_backfill import cmd_capability_backfill
            cmd_capability_backfill(
                dry_run=getattr(args, "dry_run", False),
                force=getattr(args, "force", False),
                min_sample=getattr(args, "min_sample", 5),
                lookback_days=getattr(args, "lookback_days", 30),
            )
        elif args.capability_action == "export-pack":
            from synlynk.capability_pack import run_capability_pack_export
            from synlynk import _get_db
            conn = _get_db()
            run_capability_pack_export(
                conn,
                output_path=getattr(args, "output", None),
                min_sample=getattr(args, "min_sample", 5),
            )
    elif args.command == "preflight":
        from synlynk.preflight import cmd_preflight
        cmd_preflight(
            prompt=args.prompt,
            optimize_for=getattr(args, "optimize_for", "balanced"),
            as_json=getattr(args, "as_json", False),
            pack_path=getattr(args, "pack_path", None),
        )
    elif args.command == "instructions":
        action = getattr(args, "instructions_action", None)
        if action == "status" or action is None:
            cmd_instructions_status(pre_commit=getattr(args, "pre_commit", False))
        elif action == "diff":
            cmd_instructions_diff(getattr(args, "file", None))
        elif action == "update":
            cmd_instructions_update(getattr(args, "file", None))
        elif action == "register":
            cmd_instructions_register(getattr(args, "file", None))
        elif action == "ack":
            pre_commit = getattr(args, "pre_commit", False)
            file_arg = getattr(args, "file", None)
            if not pre_commit and not file_arg:
                parser.error("the following arguments are required: file (unless --pre-commit is set)")
            cmd_instructions_ack(file_arg, pre_commit=pre_commit)
        else:
            help_parsers.get("instructions", parser).print_help()
    elif args.command == "harness":
        action = getattr(args, "harness_action", None)
        if action == "add":
            cmd_agent_add(args.name)
        elif action == "configure":
            cmd_agent_configure(args.name)
        elif action == "run":
            cmd_agent_run(
                args.name,
                dry_run=getattr(args, "dry_run", False),
                install_cron=getattr(args, "install_cron", False),
            )
        elif action == "list":
            cmd_agent_list()
        elif action == "onboard":
            from synlynk.harness_manifest import discover_and_validate
            try:
                manifest = discover_and_validate(args.harness)
                print(json.dumps(manifest, indent=2))
            except ValueError as exc:
                print(f"Error: {exc}", file=sys.stderr)
                sys.exit(1)
        elif action == "probe":
            from synlynk.harness_manifest import discover_and_validate
            manifest_path = os.path.join(".synlynk", "harnesses", f"{args.harness}.json")
            if args.discover or not os.path.exists(manifest_path):
                try:
                    manifest = discover_and_validate(args.harness)
                except ValueError as exc:
                    print(f"Error: {exc}", file=sys.stderr)
                    sys.exit(1)
            else:
                with open(manifest_path) as f:
                    manifest = json.load(f)
            print(json.dumps(manifest, indent=2))
        else:
            help_parsers.get("harness", parser).print_help()
    elif args.command == "ops":
        from synlynk.platform_ops import cmd_ops_report

        action = getattr(args, "ops_action", None)
        if action == "report" or action is None:
            code = cmd_ops_report(
                hours=getattr(args, "hours", 24) or 24,
                json_output=getattr(args, "json_output", False),
            )
            sys.exit(code)
        else:
            help_parsers.get("ops", parser).print_help()
    elif args.command == "quickstart":
        from synlynk.coldstart import cmd_quickstart
        cmd_quickstart()
    elif args.command == "start":
        try:
            git_check = subprocess.run(
                ["git", "rev-parse", "--is-inside-work-tree"],
                capture_output=True,
                text=True,
                check=False,
            )
            in_worktree = git_check.returncode == 0 and git_check.stdout.strip() == "true"
        except FileNotFoundError:
            print("Install Git, then retry `synlynk start` in a Git worktree.", file=sys.stderr)
            return
        if not in_worktree:
            print("Run `git init` here or switch to a Git worktree, then retry `synlynk start`.", file=sys.stderr)
            return
        from synlynk.coldstart import cmd_start
        cmd_start()
    elif args.command == "join":
        cmd_join(getattr(args, "invite", None))
    elif args.command == "team":
        action = getattr(args, "team_action", None)
        if action == "status" or action is None:
            cmd_team_status()
        else:
            help_parsers.get("team", parser).print_help()
    elif args.command == "decide":
        panel_members = [p.strip() for p in args.panel.split(",") if p.strip()]
        cmd_decide(
            args.topic,
            panel=panel_members,
            record=args.record,
            audit=args.audit,
            model=args.model,
            arc=getattr(args, "arc", None),
            phase=getattr(args, "phase", None),
            priority=getattr(args, "priority", None),
            goal_id=getattr(args, "goal_id", None),
        )
    elif args.command == "gc":
        from synlynk.gc_cmd import cmd_gc
        cmd_gc(dry_run=not getattr(args, "yes", False), yes=getattr(args, "yes", False), retention_days=getattr(args, "retention_days", 14), size_budget_mb=getattr(args, "size_budget_mb", 1024))
    elif args.command == "heal":
        if getattr(args, "orphans", False):
            from synlynk.heal_orphans import cmd_heal_orphans
            sys.exit(cmd_heal_orphans(args))
        if getattr(args, "cycles", False):
            from synlynk.heal_cycles import cmd_heal_cycles
            sys.exit(cmd_heal_cycles(args))
    elif args.command == "testbed":
        from synlynk.testbed.cli import run_testbed_cli
        sys.exit(run_testbed_cli(args.testbed_args or []))
    elif args.command == "docs":
        from pathlib import Path

        from synlynk import _working_tree_root

        root = Path(_working_tree_root())
        if args.docs_action == "links":
            from synlynk.docs_links import cmd_docs_links

            sys.exit(cmd_docs_links(root, json_output=args.json))
        if args.docs_action == "backfill":
            from synlynk.docs_backfill import cmd_docs_backfill

            sys.exit(cmd_docs_backfill(root, apply=args.apply, min_confidence=args.min_confidence))
        from synlynk.docs_index import cmd_docs_index

        sys.exit(cmd_docs_index(root, check=args.check))
    elif args.command == "audit-docs":
        findings = cmd_audit_docs(json_output=args.json, fix=args.fix)
        if findings and not args.fix:
            sys.exit(1)
    elif args.command == "goal":
        from synlynk.db import (
            cmd_goal_create, cmd_goal_list, cmd_goal_link, cmd_goal_status,
            cmd_goal_update,
        )
        action = getattr(args, "goal_action", None)
        if action == "create":
            cmd_goal_create(args.outcome, args.criterion, deadline=args.deadline, role=args.role, kind=getattr(args, "kind", "feature"))
        elif action == "place":
            from synlynk.db import cmd_goal_place_post_launch
            try:
                result = cmd_goal_place_post_launch(args.goal_id, args.reason, role=args.role)
            except (ValueError, RuntimeError) as exc:
                print(f"Error: {exc}", file=sys.stderr)
                sys.exit(1)
            print("Goal placed post-launch.")
            sys.exit(result)
        elif action == "move":
            from synlynk.db import cmd_goal_move
            try:
                result = cmd_goal_move(args.goal_id, args.arc, args.reason, role=args.role)
            except (ValueError, RuntimeError) as exc:
                print(f"Error: {exc}", file=sys.stderr)
                sys.exit(1)
            print(f"Goal moved to {args.arc}.")
            sys.exit(result)
        elif action == "list":
            cmd_goal_list(kind=getattr(args, "kind", None))
        elif action == "link":
            decision_id = getattr(args, "decision_id", None)
            if bool(args.story_id) == bool(decision_id):
                print("Error: provide exactly one of story_id or --decision", file=sys.stderr)
                sys.exit(1)
            if decision_id:
                from synlynk.db import cmd_decision_link_goal
                try:
                    cmd_decision_link_goal(decision_id, args.goal_id)
                except ValueError as exc:
                    print(f"Error: {exc}", file=sys.stderr)
                    sys.exit(1)
            else:
                cmd_goal_link(args.story_id, args.goal_id, secondary=args.secondary)
        elif action == "status" or action is None:
            cmd_goal_status()
        elif action == "update":
            cmd_goal_update(
                args.goal_id,
                status=args.status,
                deadline=args.deadline,
                supersede_with=args.supersede_with,
            )
        elif action == "packaging":
            from synlynk.db import cmd_goal_packaging
            sys.exit(cmd_goal_packaging(
                args.goal_id,
                independent_phases=args.independent_phases,
            ))
        else:
            help_parsers.get("goal", parser).print_help()
    elif args.command == "intent":
        from synlynk.intent import capture_intent, list_intents
        if args.intent_action == "capture":
            print(json.dumps(capture_intent(args.text), indent=2, sort_keys=True))
        elif args.intent_action == "list":
            print(json.dumps(list_intents(), indent=2, sort_keys=True))
        else:
            help_parsers.get("intent", parser).print_help()
    elif args.command == "governs":
        from synlynk.governs_cli import cmd_governs_sweep, cmd_governs, cmd_governs_start, cmd_governs_audit, cmd_governs_rephase, cmd_governs_reconcile_unplaced
        action = getattr(args, "governs_action", None)
        if action == "start":
            goal_id, phase_id = cmd_governs_start(
                outcome=args.outcome,
                criterion=args.criterion,
                version=args.version,
                phase_title=args.phase_title,
                deadline=args.deadline,
                role=args.role,
                kind=args.kind,
                unplaced=args.unplaced,
                placement_reason=args.placement_reason,
            )
            print(f"GOVERNS started: {goal_id} phase={phase_id or 'unplaced'}")
        elif action == "audit":
            result = cmd_governs_audit(strict=getattr(args, "strict", False))
            print(json.dumps(result, indent=2, sort_keys=True))
        elif action == "rephase":
            cmd_governs_rephase(args.goal_id, args.phase_id, args.reason, role=args.role)
            print(f"GOVERNS rephased: {args.goal_id} -> phase {args.phase_id}")
        elif action == "reconcile-unplaced":
            count = cmd_governs_reconcile_unplaced(role=args.role)
            print(f"GOVERNS annotated {count} legacy unplaced goals")
        elif action == "sweep":
            cmd_governs_sweep(dry_run=getattr(args, "dry_run", False), strict=getattr(args, "strict", False), verbose=getattr(args, "verbose", False))
        else:
            cmd_governs(full=getattr(args, "full", False))
    elif args.command == "local":
        from synlynk.local_agent import (
            cmd_local_doctor,
            local_pilot_status,
            record_local_pilot_review,
            render_local_pilot_resume_preflight,
            render_local_pilot_status,
            resume_local_pilot,
            start_local_pilot_review,
        )
        if args.local_action == "doctor":
            sys.exit(cmd_local_doctor(init=args.init))
        elif args.local_action == "pilot":
            if args.local_pilot_action == "status":
                payload = local_pilot_status()
            elif args.local_pilot_action == "review-start":
                payload = start_local_pilot_review(args.job_id)
            elif args.local_pilot_action == "record-review":
                payload = record_local_pilot_review(
                    args.job_id, args.reviewer, args.verdict, args.rationale
                )
            elif args.local_pilot_action == "resume":
                if not sys.stdin.isatty() or not sys.stdout.isatty():
                    raise ValueError("Local pilot resume requires an interactive terminal")
                from synlynk import _get_db

                conn = _get_db()
                try:
                    print("Current Local pilot status:")
                    print(json.dumps(local_pilot_status(), indent=2, sort_keys=True))
                    payload = resume_local_pilot(
                        os.getcwd(), conn, args.remediation_ref, args.verification_ref, input,
                        lambda preflight: print(render_local_pilot_resume_preflight(preflight)),
                    )
                finally:
                    conn.close()
            else:
                local_pilot_parser.print_help()
                return
            if getattr(args, "json_output", False):
                print(json.dumps(payload, sort_keys=True))
            elif args.local_pilot_action == "status":
                print(render_local_pilot_status(payload))
            else:
                print(json.dumps(payload, indent=2, sort_keys=True))
        else:
            help_parsers.get("local", parser).print_help()
    elif args.command == "gateway":
        if args.gateway_cmd == "probe":
            from synlynk.gateway import cmd_gateway_probe
            sys.exit(cmd_gateway_probe(gateway=args.gateway, config_path=args.config))
        elif args.gateway_cmd == "dispatch":
            from synlynk.gateway import cmd_gateway_dispatch
            sys.exit(cmd_gateway_dispatch(args.model, args.prompt, config_path=args.config))
        else:
            help_parsers.get("gateway", parser).print_help()
    elif args.command == "models":
        from synlynk.models import cmd_models_discover, cmd_models_list, cmd_models_show
        action = getattr(args, "models_action", None)
        if action == "list":
            cmd_models_list(json_output=args.json_output)
        elif action == "show":
            try:
                cmd_models_show(args.model_id, json_output=args.json_output)
            except ValueError as exc:
                print(f"Error: {exc}")
                sys.exit(1)
        elif action == "discover":
            cmd_models_discover(json_output=args.json_output)
        else:
            help_parsers.get("models", parser).print_help()
    elif args.command == "domain":
        from synlynk.domain_cli import (
            cmd_domain_inspect,
            cmd_domain_lifecycle,
            cmd_domain_list,
            cmd_domain_status,
        )

        action = getattr(args, "domain_action", None)
        if action == "list":
            sys.exit(cmd_domain_list())
        elif action == "inspect":
            sys.exit(cmd_domain_inspect(args.domain_id))
        elif action == "status":
            sys.exit(cmd_domain_status())
        elif action in {"draft", "validate", "review", "approve", "activate", "enroll",
                        "drift", "upgrade", "rollback"}:
            sys.exit(cmd_domain_lifecycle(args))
        else:
            help_parsers.get("domain", parser).print_help()
    elif args.command == "media":
        from synlynk.media import cmd_media_generate
        action = getattr(args, "media_action", None)
        if action == "generate":
            cmd_media_generate(
                media_type=getattr(args, "type", "all"),
                title=getattr(args, "title", "Autonomous Growth & Marketing Engine"),
                output=getattr(args, "output", None),
            )
        else:
            help_parsers.get("media", parser).print_help()
    elif args.command == "tool":
        from synlynk.tool_installer import install_tool
        action = getattr(args, "tool_action", None)
        if action == "install":
            tool_name = getattr(args, "tool_name", None)
            if not tool_name:
                help_parsers.get("tool", parser).print_help()
                sys.exit(1)
            try:
                success = install_tool(tool_name)
                if not success:
                    print(f"Installation of {tool_name} failed. See error output above.", file=sys.stderr)
                    sys.exit(1)
                print(f"Successfully installed {tool_name}.")
            except ValueError as exc:
                print(f"Error: {exc}", file=sys.stderr)
                sys.exit(1)
        else:
            help_parsers.get("tool", parser).print_help()
    elif args.command == "pack":
        from synlynk.pack import cmd_pack
        sys.exit(cmd_pack(args))
    elif args.command == "connector":
        if getattr(args, "connector_action", None) != "add":
            connector_parser.print_help()
        else:
            from synlynk.connectors import ConnectorInvalid, add_connector
            from synlynk.product_store import identity_slug_from_config
            try:
                secret = None
                if args.secret_file:
                    secret = Path(args.secret_file).read_text()
                add_connector(
                    identity_slug_from_config("."), type_id=args.type_id,
                    home_repo=args.home_repo, reach=args.reach,
                    allowlist=args.allowlist, protocol=args.protocol,
                    provider=args.provider, secret=secret,
                )
                print(f"  added connector '{args.type_id}'")
            except (ConnectorInvalid, OSError, ValueError) as exc:
                print(f"  connector add refused: {exc}", file=sys.stderr)
                raise SystemExit(1)
    elif args.command == "impact":
        from synlynk.impact import cmd_impact
        sys.exit(cmd_impact(args))
    elif args.command == "mesh":
        from synlynk.mesh import cmd_multirepo_mesh
        sys.exit(cmd_multirepo_mesh(args))
    elif args.command == "spike":
        from synlynk.spike import cmd_spike
        sys.exit(cmd_spike(args))
    elif args.command == "scan":
        cmd_scan(
            deep=getattr(args, "deep", False),
            status=getattr(args, "status", False),
            refresh=getattr(args, "refresh", False),
            add_path=getattr(args, "add_path", None),
            remove_path=getattr(args, "remove_path", None),
            dry_run=getattr(args, "dry_run", False),
            workspace_name=getattr(args, "workspace_name", None),
            no_tui=getattr(args, "no_tui", False),
        )
    elif args.command == "workspace":
        if getattr(args, "workspace_action", None) == "add-repo":
            from synlynk.workspace import cmd_workspace_add_repo
            sys.exit(cmd_workspace_add_repo(args))
        else:
            help_parsers.get("workspace", parser).print_help()
    elif args.command == "migrate":
        cmd_migrate(
            dry_run=getattr(args, "dry_run", False),
            recover=getattr(args, "recover", False),
            setup_dr=getattr(args, "setup_dr", False),
        )
    elif args.command == "rollback":
        from synlynk.rollback import cmd_rollback
        cmd_rollback(
            last=getattr(args, "last", False) or not (getattr(args, "op_id", None) or getattr(args, "clear", False)),
            op_id=getattr(args, "op_id", None),
            clear=getattr(args, "clear", False),
        )
    elif args.command == "probe":
        _warn_deprecated_harness_flag(cli_tokens)
        if getattr(args, "deps", False):
            sys.exit(cmd_probe_deps(getattr(args, "harness", None)))
        cmd_probe(
            agent=getattr(args, "harness", None),
            write_fence=not getattr(args, "no_fence", False),
        )
    elif args.command == "doctor":
        sys.exit(cmd_doctor(args))
    elif args.command == "report":
        from synlynk.report_cmd import cmd_report

        sys.exit(cmd_report(args))
    elif args.command == "worktree":
        from synlynk.worktree import cmd_worktree_audit, cmd_worktree_clean
        action = getattr(args, "worktree_action", None)
        if action == "audit":
            cmd_worktree_audit(json_output=args.json_output)
        elif action == "clean":
            cmd_worktree_clean(
                apply=args.apply,
                json_output=args.json_output,
                prune_siblings=getattr(args, "prune_siblings", False),
            )
        else:
            help_parsers.get("worktree", parser).print_help()
    elif args.command == "notify":
        if getattr(args, "notify_command", None) == "slack":
            args.func(args)
        else:
            notify_parser.print_help()
    elif args.command == "roles":
        cmd_roles(fix=getattr(args, "fix", False))
    elif args.command == "release":
        if args.release_action == "request-approval":
            from synlynk.release_approval_request import request_release_approval

            if any((args.post_release, args.auto_publish, args.check_docs, args.dry_run,
                    args.minor, args.pr_mode, args.waive)):
                parser.error("request-approval cannot be combined with release preparation flags")
            try:
                print(request_release_approval(".", args.version, args.role))
            except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
                parser.exit(1, f"Release approval request failed: {exc}\n")
        elif getattr(args, "post_release", False):
            from synlynk.release_sop import execute_post_release_sop
            res = execute_post_release_sop(
                version=getattr(args, "version", None),
                dry_run=getattr(args, "dry_run", False),
            )
            print(f"Autonomous Post-Release SOP result: ok={res.get('success')}")
            if args.dry_run:
                print(f"Release approval rehearsal: {res['steps']['approval']['message']}")
        else:
            rel_kwargs = {
                "dry_run": getattr(args, "dry_run", False),
                "version": getattr(args, "version", None),
                "minor": getattr(args, "minor", False),
                "role": getattr(args, "role", "dev"),
                "check_docs": getattr(args, "check_docs", False),
                "pr_mode": getattr(args, "pr_mode", False),
                "waive": getattr(args, "waive", None),
            }
            if getattr(args, "auto_publish", False):
                rel_kwargs["auto_publish"] = True
            cmd_release(**rel_kwargs)
    elif args.command == "release-split":
        if getattr(args, "release_split_action", None) == "approve":
            from synlynk.db import cmd_release_split_approve
            sys.exit(cmd_release_split_approve(
                goal_id=args.goal_id,
                phase=args.phase,
                role=getattr(args, "role", "pm"),
            ))
        else:
            help_parsers.get("release-split", parser).print_help()
    elif args.command == "marketing":
        if getattr(args, "marketing_action", None) == "ceremony":
            cmd_marketing_ceremony(
                version=getattr(args, "version", None),
                dry_run=getattr(args, "dry_run", False),
                skip_build=getattr(args, "skip_build", False),
            )
        elif getattr(args, "marketing_action", None) == "sync-pr":
            cmd_marketing_sync_pr(
                pr_number=getattr(args, "pr_number"),
                dry_run=getattr(args, "dry_run", False),
            )
        else:
            help_parsers.get("marketing", parser).print_help()
    elif args.command == "viz":
        cmd_viz(args)
    elif args.command == "exit":
        sys.exit(cmd_exit(dry_run=not args.confirm, remove_docs=args.remove_docs))
    elif args.command == "repair":
        sys.exit(cmd_repair(dry_run=not args.confirm))
    elif args.command == "sync":
        if getattr(args, "daily", False) or getattr(args, "json", False):
            from synlynk.greenfield.daily_sync import generate_daily_sync, format_cli_greeting
            sync_data = generate_daily_sync(".")
            if getattr(args, "json", False):
                print(json.dumps(sync_data, indent=2))
            else:
                print(format_cli_greeting(sync_data))
            return
        sys.exit(cmd_sync(dry_run=not args.confirm, repair_sops=getattr(args, "repair_sops", False)))
    elif args.command == "configure":
        if getattr(args, "configure_target", None) == "agent":
            flags = {}
            for item in args.flag or []:
                key, sep, val = item.partition("=")
                flags[key] = val if sep else True
            envs = dict(item.split("=", 1) for item in args.env) if args.env else {}
            cmd_configure_agent(args.name, flags=flags, envs=envs, network_deps=args.network_dep)
        elif getattr(args, "configure_target", None) == "openrouter":
            from synlynk.gateway import cmd_configure_openrouter
            sys.exit(cmd_configure_openrouter(
                key=getattr(args, "key", None),
                models=getattr(args, "models", None),
                base_url=getattr(args, "base_url", None),
                disable=getattr(args, "disable", False),
                probe=getattr(args, "probe", False),
                config_path=getattr(args, "config", ".synlynk/registry.json"),
            ))
        else:
            help_parsers.get("configure", parser).print_help()
    elif args.command == "identity":
        action = getattr(args, "identity_action", None)
        if action == "init" or action is None:
            role = getattr(args, "role", None)
            pack_id = getattr(args, "pack", "software-product")
            if role:
                try:
                    cmd_identity_init_role(role, pack_id=pack_id)
                except Exception as exc:
                    from synlynk.team import IdentityAlreadyProvisioned, UnknownType
                    if isinstance(exc, (IdentityAlreadyProvisioned, UnknownType)):
                        print(f"  identity init refused: {exc}", file=sys.stderr)
                        raise SystemExit(1)
                    raise
            else:
                from synlynk.product_store import identity_slug_from_config
                from synlynk.types_registry import seed_canonical_types
                seed_canonical_types(identity_slug_from_config("."), pack_id)
                cmd_identity_init()
        elif action == "list":
            cmd_identity_list()
        elif action == "revoke":
            import getpass
            from synlynk.team import cmd_identity_revoke
            cmd_identity_revoke(args.role, actor=getpass.getuser())
        elif action in ("whoami", "triplet", "show"):
            from synlynk.attribution import cmd_whoami
            sys.exit(cmd_whoami(args))
        else:
            help_parsers.get("identity", parser).print_help()
    elif args.command == "whoami":
        from synlynk.attribution import cmd_whoami
        sys.exit(cmd_whoami(args))
    elif args.command == "type":
        if getattr(args, "type_action", None) == "create":
            from synlynk.product_store import identity_slug_from_config
            from synlynk.types_registry import type_create, TypeExists, UnknownKind
            try:
                type_create(identity_slug_from_config("."), args.type_id, args.kind)
                print(f"  created type '{args.type_id}'")
            except (TypeExists, UnknownKind) as exc:
                print(f"  type create refused: {exc}", file=sys.stderr)
                raise SystemExit(1)
        elif getattr(args, "type_action", None) == "seed":
            from synlynk.product_store import identity_slug_from_config
            from synlynk.types_registry import seed_canonical_types
            seed_canonical_types(identity_slug_from_config("."), args.pack)
            print(f"  seeded pack '{args.pack}'")
        elif getattr(args, "type_action", None) == "relabel":
            from synlynk.product_store import identity_slug_from_config
            from synlynk.types_registry import UnknownType, relabel_type
            try:
                relabel_type(identity_slug_from_config("."), args.type_id, args.label)
                print(f"  relabeled type '{args.type_id}'")
            except (UnknownType, ValueError) as exc:
                print(f"  type relabel refused: {exc}", file=sys.stderr)
                raise SystemExit(1)
        else:
            type_parser.print_help()
    elif args.command == "events":
        action = getattr(args, "events_action", None)
        if action == "tail":
            cmd_events_tail(event_type=args.event_type, limit=args.limit)
        else:
            help_parsers.get("events", parser).print_help()
    elif args.command == "session":
        action = getattr(args, "session_action", None)
        from synlynk.db import (
            cmd_session_open, cmd_session_status, cmd_session_checkpoint, cmd_session_close,
        )
        if action == "open":
            cmd_session_open(args.title, goal_id=args.goal_id)
        elif action == "status":
            cmd_session_status()
        elif action == "checkpoint":
            cmd_session_checkpoint()
        elif action == "close":
            cmd_session_close(disposition=args.disposition, summary=args.summary)
        elif action == "bearings":
            from synlynk.bearings import cmd_bearings
            cmd_bearings(inject_file=getattr(args, "inject", None))
        else:
            help_parsers.get("session", parser).print_help()
    elif args.command == "bearings":
        from synlynk.bearings import cmd_bearings
        cmd_bearings(inject_file=getattr(args, "inject", None))
    elif args.command == "autonomy":
        from synlynk.autonomy import (
            get_autonomy_mode, set_autonomy_mode,
            promote_agent_autonomy, demote_agent_autonomy,
            AutonomyLevel
        )
        action = getattr(args, "autonomy_action", None)
        if action == "set":
            mode = set_autonomy_mode(args.mode)
            print(f"  ✓ autonomy_mode = {mode.value}")
        elif action == "status":
            from synlynk.db import _get_db
            conn = _get_db()
            try:
                rows = conn.execute(
                    "SELECT agent_id, role, archetype_id, autonomy_level, domain_autonomy_caps FROM workspace_agents"
                ).fetchall()
                print("\n  AGENT AUTONOMY STATUS (Horizon 3)")
                print(f"  {'AGENT':<18} {'ROLE':<15} {'ARCHETYPE':<15} {'LEVEL':<15} {'CAP':<15}")
                print("  " + "─" * 75)
                for r in rows:
                    print(f"  {r[0]:<18} {str(r[1] or ''):<15} {str(r[2] or ''):<15} {str(r[3] or 'L1_ADVISORY'):<15} {str(r[4] or 'none'):<15}")
                print()
            finally:
                conn.close()
        elif action == "promote":
            new_level = promote_agent_autonomy(args.agent, args.to, authorized_by="human")
            print(f"  ✓ Promoted agent '{args.agent}' to {new_level.value} (authorized by human)")
        elif action == "demote":
            new_level = demote_agent_autonomy(args.agent, reason=args.reason, tripped_by="operator")
            print(f"  ⚠ Demoted agent '{args.agent}' to {new_level.value} ({args.reason})")
        else:
            mode = get_autonomy_mode()
            print(f"  Autonomy mode: {mode.value}")
    elif args.command == "board":
        from synlynk.board_governance import ProposalGate, create_proposal, load_proposal, sign_proposal
        action = getattr(args, "board_action", None)
        if action == "propose":
            prop = create_proposal(
                ProposalGate(args.gate), args.title,
                description=args.description, budget_usd=args.budget)
            print(f"  ✓ Proposal created: {prop.proposal_id} (status={prop.status.value})")
        elif action == "sign":
            prop = sign_proposal(args.proposal_id, key_path=args.key_path)
            print(f"  ✓ Proposal {prop.proposal_id} signed by {prop.signer_identity} (status={prop.status.value})")
        elif action == "show":
            prop = load_proposal(args.proposal_id)
            if prop is None:
                print(f"  ✗ Proposal {args.proposal_id} not found")
            else:
                print(json.dumps(prop.to_dict(), indent=2))
        else:
            help_parsers.get("board", parser).print_help()
    elif args.command == "concierge":
        from synlynk.concierge import synthesize_github_issue
        action = getattr(args, "concierge_action", None)
        if action == "synthesize":
            answers = {
                "title": args.title, "problem": args.problem,
                "scope": args.scope, "criteria": args.criteria,
            }
            body = synthesize_github_issue(answers)
            if args.out:
                with open(args.out, "w", encoding="utf-8") as f:
                    f.write(body)
                print(f"  ✓ Synthesized proposal written to {args.out}")
            else:
                print(body)
        else:
            help_parsers.get("concierge", parser).print_help()
    elif args.command == "addon":
        from synlynk.addon import install_addon_bundle, list_available_addons
        action = getattr(args, "addon_action", None)
        if action == "install":
            install_addon_bundle(args.bundle)
            print(f"  ✓ Add-on bundle installed: {args.bundle}")
        else:
            for name in list_available_addons():
                print(f"  - {name}")
    elif args.command == "hook":
        from synlynk import session_hooks
        try:
            return session_hooks.run(args.agent, args.event, sys.stdin)
        finally:
            sys.exit(0)
    elif args.command == "context":
        from synlynk.context_compaction import checkpoint, pack, inject
        import getpass

        if args.context_action == "checkpoint":
            username = getpass.getuser()
            wrote = checkpoint(story_id=args.story_id, username=username)
            print("checkpoint written" if wrote else "checkpoint already current (no-op)")
        elif args.context_action == "pack":
            username = getpass.getuser() if args.auto_checkpoint else None
            content_pack = pack(
                story_id=args.story_id,
                task_description=args.task_description,
                username=username,
                auto_checkpoint=args.auto_checkpoint,
            )
            print(inject(content_pack))
    elif args.command == "spec":
        from synlynk.spec_lint import cmd_spec_lint
        sys.exit(cmd_spec_lint(args))
    elif args.command == "tui":
        from synlynk.tui import main as tui_main
        code = tui_main()
        return code if isinstance(code, int) else 0
    else:
        parser.print_help()


class _StderrTee:
    """Forward stderr while retaining only a bounded first non-empty line."""

    _MAX_CAPTURED_LINE = 2048

    def __init__(self, target):
        self.target = target
        self.first_line = ""

    def write(self, text):
        result = self.target.write(text)
        if not self.first_line:
            for character in text:
                if character in "\r\n":
                    if self.first_line:
                        break
                    continue
                if len(self.first_line) < self._MAX_CAPTURED_LINE:
                    self.first_line += character
                if len(self.first_line) == self._MAX_CAPTURED_LINE:
                    break
        return result

    def flush(self):
        return self.target.flush()

    def __getattr__(self, name):
        return getattr(self.target, name)


def _system_exit_code(exc: SystemExit) -> int:
    if exc.code is None:
        return 0
    if isinstance(exc.code, int):
        return exc.code
    return 1


def run_with_recorder(argv=None) -> int:
    """Run the CLI and best-effort record its outcome without changing it."""
    from synlynk.state_registry import MissingStateRegistration

    cli_tokens = list(argv) if argv is not None else sys.argv[1:]
    selected_command = _command_from_argv(cli_tokens)
    if selected_command == "features":
        from synlynk.features import cmd_features

        args = build_parser(selected_command).parse_args(cli_tokens)
        return cmd_features(args.out)
    if selected_command == "report":
        result = _dispatch_command(cli_tokens)
        return result if isinstance(result, int) else 0
    if _is_observe_upgrade_request(cli_tokens):
        # Observe mode is read-only: skip the flight recorder so running the
        # report from an initialized workspace leaves it unchanged.
        result = _dispatch_command(cli_tokens)
        return result if isinstance(result, int) else 0

    started = time.monotonic()
    stderr_capture = _StderrTee(sys.stderr)
    stdout_capture = _StderrTee(sys.stdout)
    exit_code = 0
    error = ""
    prerequisite_failure = False
    try:
        with contextlib.redirect_stderr(stderr_capture), contextlib.redirect_stdout(stdout_capture):
            result = _dispatch_command(cli_tokens)
        exit_code = result if isinstance(result, int) else 0
        return exit_code
    except MissingStateRegistration as exc:
        exit_code = 1
        error = str(exc)
        if selected_command not in {"doctor", "capability", "status"}:
            raise
        print(f"Error: {error}", file=sys.stderr)
        prerequisite_failure = True
        return exit_code
    except SystemExit as exc:
        exit_code = _system_exit_code(exc)
        prerequisite_failure = isinstance(exc, _RepositoryPrerequisiteError)
        raise
    except BaseException as exc:
        exit_code = 1
        error = str(exc)
        raise
    finally:
        if stderr_capture.first_line:
            error = stderr_capture.first_line
        if not (selected_command == "dispatch" and "--dry-run" in cli_tokens):
            try:
                from synlynk import flight_recorder

                flight_recorder.record(
                    os.getcwd(),
                    command=selected_command or "",
                    flags=cli_tokens,
                    exit_code=exit_code,
                    duration=time.monotonic() - started,
                    error=error,
                )
            except Exception:
                pass
        usage_mistake = exit_code == 2 and (
            error.startswith("usage:")
            or "invalid choice" in error
            or "unrecognized arguments" in error
        )
        benign_empty = stdout_capture.first_line == "no captured session"
        non_tty_prerequisite = (
            selected_command == "launch"
            and error.startswith("synlynk launch needs an interactive terminal.")
        )
        if (
            exit_code != 0
            and not usage_mistake
            and not benign_empty
            and not prerequisite_failure
            and not non_tty_prerequisite
        ):
            from synlynk.report_cmd import report_hint

            print(report_hint(), file=sys.stderr)


def main(argv=None) -> int:
    return run_with_recorder(argv)

if __name__ == "__main__":
    main()
