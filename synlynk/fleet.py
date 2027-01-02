"""Fleet operability helpers: Core 4 instruction files, nested state.db, doctor hard-fail."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, List, Optional, Sequence

try:
    import fcntl
except ImportError:  # pragma: no cover - POSIX-only file locking
    fcntl = None

from synlynk._constants import (
    AGENT_BUILDER_ONLY,
    HARNESS_CAPABILITY_BASELINES,
    CORE_FLEET,
    CORE_INSTRUCTION_FILES,
    EXPERIMENTAL_FLEET,
    MATRIX_LIVE_BUDGET_USD,
    PROVEN_FRESHNESS_DAYS,
    _CODEX_NETWORK_PERMISSION,
)

# Trivial live-smoke prompt: forces a real headless agent turn without file edits.
_LIVE_SMOKE_PROMPT = (
    "Reply with exactly the single word pong and nothing else. "
    "Do not run tools, edit files, or ask questions."
)
_LIVE_SMOKE_TIMEOUT_S = 90
# Flat estimate per live cell when token scrape is unavailable (budget accounting).
_LIVE_SMOKE_COST_USD = 0.25


def resolve_fleet(config: dict = None, *, probe_versions: bool = True) -> dict:
    """Resolve current CLI availability and workspace configuration by harness."""
    from synlynk import AGENT_DISCOVERY_DEFAULTS, _check_agent_functional, load_config
    from synlynk.gateway import _read_gateway_config

    if config is None:
        config = load_config()

    # Allow per-project overrides of discovery paths.
    discovery_paths = AGENT_DISCOVERY_DEFAULTS.copy()
    discovery_paths.update(config.get("agent_discovery_paths", {}))

    configured_agents = set(config.get("workgroup_agents") or ()) | set(config.get("agents") or {})
    gateways = _read_gateway_config(".synlynk/registry.json")
    openrouter = gateways.get("openrouter", {})
    fleet = {}
    for name, defaults in HARNESS_CAPABILITY_BASELINES.items():
        path = discovery_paths.get(name)
        cli = defaults["cli"]
        gateway = name == "openrouter"
        cli_path = None if gateway else shutil.which(cli)
        version = _check_agent_functional(cli) if probe_versions and not gateway else None
        installed = bool(version) if probe_versions else cli_path is not None
        configured = name in configured_agents or bool(path and os.path.exists(path))
        if gateway:
            configured = isinstance(openrouter, dict) and bool(openrouter.get("enabled"))
        availability = "unavailable"
        if installed:
            availability = "configured" if configured else "installed"
        elif gateway and configured:
            availability = "configured"
        fleet[name] = {
            "name": name,
            "cli": cli,
            "version": version,
            "functional": version is not None,
            "configured": configured,
            "detected": installed or cli_path is not None or (gateway and configured),
            "availability": availability,
            "path": cli_path,
            "roles": defaults["roles"],
            "capabilities": defaults["strengths"],
            "non_interactive_flags": defaults["non_interactive_flags"],
            "discovery_path": path or "",
        }
    return fleet


def check_core_instruction_files(
    root: str | Path, agents: Iterable[str] | None = None
) -> List[str]:
    """Return core agent names whose instruction files are missing under root."""
    root = Path(root)
    agents = list(agents) if agents is not None else sorted(CORE_FLEET)
    missing = []
    for agent in agents:
        if agent not in CORE_FLEET:
            continue
        rel = CORE_INSTRUCTION_FILES.get(agent)
        if not rel:
            continue
        if not (root / rel).is_file():
            missing.append(agent)
    return missing


def find_nested_product_state_dbs(root: str | Path) -> List[str]:
    """Paths under worktrees that look like product ledgers (not intentional empty)."""
    root = Path(root)
    hits = []
    for base in ("worktrees", ".worktrees", ".claude/worktrees"):
        d = root / base
        if not d.is_dir():
            continue
        for p in d.rglob("state.db"):
            parts = set(p.parts)
            if ".synlynk" in parts or p.parent.name == ".synlynk":
                hits.append(str(p))
    return hits


def sandbox_fallback_db_path(cwd: Optional[str] = None) -> str:
    """Path for #650 empty-DB fallback that never lands under a job worktree.

    Prefer cwd/.synlynk/state.db only when cwd is not a nested worktree tree.
    Otherwise use $TMPDIR/synlynk-sandbox/<hash>/state.db so matrix/doctor
    nested_state stays green after dispatch.
    """
    cwd = os.path.abspath(cwd or os.getcwd())
    candidate = os.path.join(cwd, ".synlynk", "state.db")
    if not is_nested_worktree_state_path(candidate):
        return candidate
    import hashlib

    key = hashlib.md5(cwd.encode()).hexdigest()[:12]
    return os.path.join(tempfile.gettempdir(), "synlynk-sandbox", key, "state.db")


def purge_nested_product_state_under(worktree_path: str) -> int:
    """Delete product state.db (+ wal/shm) under a single worktree. Returns count removed."""
    if not worktree_path or not os.path.isdir(worktree_path):
        return 0
    root = Path(worktree_path)
    removed = 0
    for p in root.rglob("state.db"):
        parts = set(p.parts)
        if ".synlynk" not in parts and p.parent.name != ".synlynk":
            continue
        for candidate in (
            p,
            Path(str(p) + "-wal"),
            Path(str(p) + "-shm"),
            Path(str(p) + "-journal"),
        ):
            if candidate.is_file():
                try:
                    candidate.unlink()
                    removed += 1
                except OSError:
                    pass
    return removed


def is_nested_worktree_state_path(path: str) -> bool:
    """True if path sits under a job/feature worktree layout (not canonical home)."""
    norm = os.path.abspath(path).replace("\\", "/")
    return any(seg in norm for seg in ("/worktrees/", "/.worktrees/", "/.claude/worktrees/"))


def assert_not_nested_product_ledger(path: str, *, home_writable: bool) -> None:
    """Refuse product ledger under worktrees when the home canonical path is usable."""
    if home_writable and is_nested_worktree_state_path(path):
        raise RuntimeError(
            f"nested product state.db refused ({path}); "
            "use canonical ~/.synlynk/projects/<key>/state.db"
        )


def doctor_hard_fail(
    *,
    tc_results: dict,
    missing_instructions: Sequence[str],
    nested_state_dbs: Sequence[str],
) -> bool:
    """True if doctor should exit non-zero for Core fail-closed conditions.

    TC-5 is intentionally ignored for hard fail (warn-only).
    """
    if missing_instructions or nested_state_dbs:
        return True
    if not tc_results.get("tc2", True):
        return True
    if not tc_results.get("tc3", True):
        return True
    return False


def terminal_status_for_unknown_exit() -> str:
    """Terminal summary label when a job ends without a verified exit code.

    Never emit bare UNKNOWN as a terminal status — operators must treat
    ambiguous exits as FAILED_UNVERIFIED and inspect the worktree.
    """
    return "FAILED_UNVERIFIED (exit unknown)"


@dataclass
class MatrixCellResult:
    home: str
    cell: str
    tier: int
    status: str  # green|red|incomplete|na
    detail: str = ""
    cost_usd: float = 0.0


def new_run_id() -> str:
    """Opaque id for one selftest --matrix invocation."""
    return f"matrix-{uuid.uuid4().hex[:12]}"


def run_matrix_dry(root: str = ".") -> list[MatrixCellResult]:
    """Tier-1 dry cells for each home in CORE_FLEET (no paid agent calls)."""
    root_path = Path(root)
    missing = set(check_core_instruction_files(root_path))
    nested = find_nested_product_state_dbs(root_path)
    nested_detail = f"{len(nested)} nested product state.db" if nested else ""
    results: list[MatrixCellResult] = []

    for home in sorted(CORE_FLEET):
        instr = CORE_INSTRUCTION_FILES.get(home, "")
        if home in missing:
            results.append(
                MatrixCellResult(
                    home=home,
                    cell="instruction",
                    tier=1,
                    status="red",
                    detail=f"missing {instr}",
                )
            )
        else:
            results.append(
                MatrixCellResult(
                    home=home,
                    cell="instruction",
                    tier=1,
                    status="green",
                    detail=instr,
                )
            )

        if nested:
            results.append(
                MatrixCellResult(
                    home=home,
                    cell="nested_state",
                    tier=1,
                    status="red",
                    detail=nested_detail,
                )
            )
        else:
            results.append(
                MatrixCellResult(
                    home=home,
                    cell="nested_state",
                    tier=1,
                    status="green",
                )
            )

        baseline = HARNESS_CAPABILITY_BASELINES.get(home)
        if baseline is not None:
            flags = baseline.get("non_interactive_flags")
            detail = (
                f"baseline ok; non_interactive_flags={list(flags) if flags is not None else []}"
            )
            results.append(
                MatrixCellResult(
                    home=home,
                    cell="dispatch_dry",
                    tier=1,
                    status="green",
                    detail=detail,
                )
            )
        else:
            results.append(
                MatrixCellResult(
                    home=home,
                    cell="dispatch_dry",
                    tier=1,
                    status="red",
                    detail="not in HARNESS_CAPABILITY_BASELINES",
                )
            )

        # Builder-only homes: GH-write cell is not applicable until promoted.
        if home in AGENT_BUILDER_ONLY:
            results.append(
                MatrixCellResult(
                    home=home,
                    cell="gh_write",
                    tier=1,
                    status="na",
                    detail="builder-only",
                )
            )

    return results


def repo_has_any_core_instruction_file(root: str | Path = ".") -> bool:
    """True if cwd looks like a real multi-agent project (has ≥1 instruction file).

    Bare temp dirs used by unit tests have none — instruction preflight is skipped
    there so dispatch unit tests keep working. Real repos with CLAUDE.md/etc. enforce.
    """
    root = Path(root)
    for rel in CORE_INSTRUCTION_FILES.values():
        if (root / rel).is_file():
            return True
    return False


def preflight_blocks_dispatch(
    agent: str,
    *,
    missing_instructions: Sequence[str],
    force_agent: bool = False,
    root: str | Path = ".",
) -> bool:
    """True when Core 4 dispatch should be blocked without --force-agent.

    Only enforces when the repo already has at least one core instruction file
    (so disposable test sandboxes without CLAUDE.md/etc. are not blocked).
    """
    if force_agent:
        return False
    if agent not in CORE_FLEET:
        return False
    if agent not in set(missing_instructions):
        return False
    return repo_has_any_core_instruction_file(root)


def tier_for_agent(conn, agent: str, *, now: float | None = None) -> str:
    """Return experimental | unsupported | supported | proven for status labels."""
    if agent in EXPERIMENTAL_FLEET:
        return "experimental"
    if agent not in CORE_FLEET:
        return "unsupported"
    if conn is None:
        return "supported"
    now = time.time() if now is None else now
    try:
        dry_red = conn.execute(
            """
            SELECT 1 FROM fleet_matrix_runs
            WHERE home=? AND tier=1 AND status='red'
            ORDER BY ts DESC LIMIT 1
            """,
            (agent,),
        ).fetchone()
        # Prefer latest run_id snapshot: any red in most recent dry run for this home
        latest_run = conn.execute(
            """
            SELECT run_id FROM fleet_matrix_runs
            WHERE home=? AND tier=1
            ORDER BY ts DESC LIMIT 1
            """,
            (agent,),
        ).fetchone()
        if latest_run:
            red_in_latest = conn.execute(
                """
                SELECT 1 FROM fleet_matrix_runs
                WHERE run_id=? AND home=? AND tier=1 AND status='red'
                LIMIT 1
                """,
                (latest_run[0], agent),
            ).fetchone()
            if red_in_latest:
                return "unsupported"
        elif dry_red:
            return "unsupported"

        live_green = conn.execute(
            """
            SELECT ts FROM fleet_matrix_runs
            WHERE home=? AND tier=2 AND status='green'
            ORDER BY ts DESC LIMIT 1
            """,
            (agent,),
        ).fetchone()
        if live_green and live_green[0]:
            try:
                ts = time.mktime(time.strptime(live_green[0], "%Y-%m-%dT%H:%M:%SZ"))
            except ValueError:
                ts = 0
            if (now - ts) <= PROVEN_FRESHNESS_DAYS * 86400:
                return "proven"
    except Exception:
        pass
    return "supported"


def live_agent_smoke(
    home: str, *, timeout_s: int = _LIVE_SMOKE_TIMEOUT_S, permissions: list = None
) -> MatrixCellResult:
    """Run one real headless CLI smoke turn for *home* (no file edits)."""
    baseline = HARNESS_CAPABILITY_BASELINES.get(home) or {}
    cli = baseline.get("cli", home)
    cell = f"live_self:{home}"
    if shutil.which(cli) is None:
        return MatrixCellResult(
            home=home,
            cell=cell,
            tier=2,
            status="red",
            detail=f"{cli} not on PATH",
            cost_usd=0.0,
        )

    prompt = _LIVE_SMOKE_PROMPT
    ni = list(baseline.get("non_interactive_flags") or [])
    prompt_via_arg = baseline.get("prompt_via_arg", False)
    prompt_flag = baseline.get("prompt_flag")

    try:
        if home == "claude":
            cmd = [cli, "--print", prompt]
            proc = subprocess.run(
                cmd, capture_output=True, text=True, timeout=timeout_s
            )
        elif home == "codex":
            cmd = [cli, "exec", "-", "-s", "workspace-write"]
            if _CODEX_NETWORK_PERMISSION in (permissions or []):
                cmd += ["-c", "sandbox_workspace_write.network_access=true"]
            proc = subprocess.run(
                cmd,
                input=prompt,
                capture_output=True,
                text=True,
                timeout=timeout_s,
            )
        elif prompt_via_arg:
            cmd = [cli] + ni + ([prompt_flag, prompt] if prompt_flag else [prompt])
            proc = subprocess.run(
                cmd, capture_output=True, text=True, timeout=timeout_s
            )
        else:
            cmd = [cli] + ni
            proc = subprocess.run(
                cmd,
                input=prompt,
                capture_output=True,
                text=True,
                timeout=timeout_s,
            )
    except subprocess.TimeoutExpired:
        return MatrixCellResult(
            home=home,
            cell=cell,
            tier=2,
            status="red",
            detail=f"timeout after {timeout_s}s",
            cost_usd=_LIVE_SMOKE_COST_USD,
        )
    except OSError as exc:
        return MatrixCellResult(
            home=home,
            cell=cell,
            tier=2,
            status="red",
            detail=f"spawn failed: {exc}",
            cost_usd=0.0,
        )

    out = ((proc.stdout or "") + (proc.stderr or "")).lower()
    ok = proc.returncode == 0 and ("pong" in out or len((proc.stdout or "").strip()) > 0)
    # Some CLIs exit 0 with empty stdout on auth failure — treat auth markers as red
    auth_fail = any(
        m in out for m in ("not signed in", "login required", "unauthorized", "auth error")
    )
    if auth_fail:
        ok = False
    return MatrixCellResult(
        home=home,
        cell=cell,
        tier=2,
        status="green" if ok else "red",
        detail=(
            f"exit={proc.returncode} bytes_out={len(proc.stdout or '')}"
            if ok
            else f"exit={proc.returncode} auth_fail={auth_fail}"
        ),
        cost_usd=_LIVE_SMOKE_COST_USD if proc.returncode == 0 or ok else 0.05,
    )


def live_agent_receipt_check(
    home: str,
    task_sha256: str,
    *,
    timeout_s: int = _LIVE_SMOKE_TIMEOUT_S,
    permissions: list = None,
) -> MatrixCellResult:
    """Runs one real headless CLI turn for *home* and checks receipt-marker
    compliance: the CLI must echo SYNLYNK_TASK_RECEIVED: <digest> as its
    literal first output line (see #720 receipt protocol)."""
    from synlynk.jobs import _check_task_receipt
    from synlynk.dispatch import _render_task_receipt_instruction

    baseline = HARNESS_CAPABILITY_BASELINES.get(home) or {}
    cli = baseline.get("cli", home)
    cell = f"live_receipt:{home}"
    if shutil.which(cli) is None:
        return MatrixCellResult(
            home=home, cell=cell, tier=2, status="red",
            detail=f"{cli} not on PATH", cost_usd=0.0,
        )

    prompt = _render_task_receipt_instruction(task_sha256) + _LIVE_SMOKE_PROMPT
    ni = list(baseline.get("non_interactive_flags") or [])
    prompt_via_arg = baseline.get("prompt_via_arg", False)
    prompt_flag = baseline.get("prompt_flag")

    try:
        if home == "claude":
            cmd = [cli, "--print", prompt]
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_s)
        elif home == "codex":
            cmd = [cli, "exec", "-", "-s", "workspace-write"]
            if _CODEX_NETWORK_PERMISSION in (permissions or []):
                cmd += ["-c", "sandbox_workspace_write.network_access=true"]
            proc = subprocess.run(cmd, input=prompt, capture_output=True, text=True, timeout=timeout_s)
        elif prompt_via_arg:
            cmd = [cli] + ni + ([prompt_flag, prompt] if prompt_flag else [prompt])
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_s)
        else:
            cmd = [cli] + ni
            proc = subprocess.run(cmd, input=prompt, capture_output=True, text=True, timeout=timeout_s)
    except subprocess.TimeoutExpired:
        return MatrixCellResult(
            home=home, cell=cell, tier=2, status="red",
            detail=f"timeout after {timeout_s}s", cost_usd=_LIVE_SMOKE_COST_USD,
        )
    except OSError as exc:
        return MatrixCellResult(
            home=home, cell=cell, tier=2, status="red",
            detail=f"spawn failed: {exc}", cost_usd=0.0,
        )

    receipt_status = _check_task_receipt(proc.stdout or "", task_sha256)
    ok = proc.returncode == 0 and receipt_status == "ok"
    return MatrixCellResult(
        home=home, cell=cell, tier=2,
        status="green" if ok else "red",
        detail=f"exit={proc.returncode} receipt={receipt_status}",
        cost_usd=_LIVE_SMOKE_COST_USD if proc.returncode == 0 else 0.05,
    )


def run_matrix_live(
    root: str = ".",
    budget_usd: float = MATRIX_LIVE_BUDGET_USD,
    dispatch_fn=None,
    *,
    mock: bool = False,
) -> list[MatrixCellResult]:
    """Tier-2 live cells: one trivial self-smoke per Core 4 agent under budget.

    Phase 2 minimum grid (4 cells) to stay under $10/week. Full 4×4 can expand later.
    ``dispatch_fn(home) -> MatrixCellResult`` is injectable for tests.
    ``mock=True`` forces zero-cost green stubs (unit tests / CI without agent CLIs).
    Default is a real headless CLI smoke via :func:`live_agent_smoke`.
    """
    results: list[MatrixCellResult] = []
    spent = 0.0
    homes = sorted(CORE_FLEET)

    def _mock_dispatch(home: str) -> MatrixCellResult:
        return MatrixCellResult(
            home=home,
            cell=f"live_self:{home}",
            tier=2,
            status="green",
            detail="zero_cost_mock",
            cost_usd=0.0,
        )

    if dispatch_fn is not None:
        fn = dispatch_fn
    elif mock:
        fn = _mock_dispatch
    else:
        fn = live_agent_smoke
    remaining = list(homes)
    for home in homes:
        if spent >= budget_usd:
            for h in remaining:
                results.append(
                    MatrixCellResult(
                        home=h,
                        cell=f"live_self:{h}",
                        tier=2,
                        status="incomplete",
                        detail=f"budget exhausted (spent={spent:.2f} cap={budget_usd:.2f})",
                    )
                )
            break
        # Peek cost by calling; if would exceed, mark incomplete and stop
        cell = fn(home)
        cell.tier = 2
        if cell.home != home:
            cell.home = home
        if not cell.cell:
            cell.cell = f"live_self:{home}"
        next_spent = spent + float(cell.cost_usd or 0.0)
        if next_spent > budget_usd and spent > 0:
            # remaining including current
            for h in remaining:
                results.append(
                    MatrixCellResult(
                        home=h,
                        cell=f"live_self:{h}",
                        tier=2,
                        status="incomplete",
                        detail=f"budget would exceed (spent={spent:.2f} cap={budget_usd:.2f})",
                    )
                )
            break
        if next_spent > budget_usd and spent == 0:
            # single cell alone exceeds budget — mark incomplete
            cell.status = "incomplete"
            cell.detail = f"cell cost {cell.cost_usd:.2f} exceeds budget {budget_usd:.2f}"
            results.append(cell)
            remaining = remaining[1:]
            break
        spent = next_spent
        results.append(cell)
        remaining = remaining[1:]

    import hashlib

    receipt_task_sha256 = hashlib.sha256(b"synlynk matrix receipt check").hexdigest()

    def _mock_receipt_check(home: str) -> MatrixCellResult:
        return MatrixCellResult(
            home=home,
            cell=f"live_receipt:{home}",
            tier=2,
            status="green",
            detail="zero_cost_mock",
            cost_usd=0.0,
        )

    if dispatch_fn is not None:
        receipt_fn = dispatch_fn
    elif mock:
        receipt_fn = _mock_receipt_check
    else:
        receipt_fn = lambda home: live_agent_receipt_check(home, receipt_task_sha256)
    remaining = list(homes)
    for home in homes:
        if spent >= budget_usd:
            for h in remaining:
                results.append(
                    MatrixCellResult(
                        home=h,
                        cell=f"live_receipt:{h}",
                        tier=2,
                        status="incomplete",
                        detail=f"budget exhausted (spent={spent:.2f} cap={budget_usd:.2f})",
                    )
                )
            break
        cell = receipt_fn(home)
        cell.tier = 2
        if cell.home != home:
            cell.home = home
        cell.cell = f"live_receipt:{home}"
        next_spent = spent + float(cell.cost_usd or 0.0)
        if next_spent > budget_usd and spent > 0:
            for h in remaining:
                results.append(
                    MatrixCellResult(
                        home=h,
                        cell=f"live_receipt:{h}",
                        tier=2,
                        status="incomplete",
                        detail=f"budget would exceed (spent={spent:.2f} cap={budget_usd:.2f})",
                    )
                )
            break
        if next_spent > budget_usd and spent == 0:
            cell.status = "incomplete"
            cell.detail = f"cell cost {cell.cost_usd:.2f} exceeds budget {budget_usd:.2f}"
            results.append(cell)
            remaining = remaining[1:]
            break
        spent = next_spent
        results.append(cell)
        remaining = remaining[1:]
    return results


_FLEET_UPGRADE_TOOLS = {
    "CLAUDE.md": "claude",
    "GEMINI.md": "agy",
    "AGENTS.md": "codex",
    "GROK.md": "grok",
}
_FLEET_UPGRADE_FILES = tuple(_FLEET_UPGRADE_TOOLS)
_START_FENCE_LINE = re.compile(r"^[ \t]*<!-- synlynk:start[^>]* -->[ \t]*$", re.MULTILINE)
_END_FENCE_LINE = re.compile(r"^[ \t]*<!-- synlynk:end -->[ \t]*$", re.MULTILINE)
_HARNESS_START_LINE = re.compile(r"^[ \t]*<!-- synlynk:harness\b[^>]* -->[ \t]*$")
_HARNESS_END_LINE = re.compile(r"^[ \t]*<!-- /synlynk:harness -->[ \t]*$")
_HASH_MARKER_LINE = re.compile(r"^[ \t]*# synlynk:(?:start|end)\b", re.MULTILINE)
_PROTECTED_BRANCHES = {"main", "master"}
_WORKSPACE_LOCK_GUARD = threading.Lock()
_WORKSPACE_THREAD_LOCKS: dict[str, threading.Lock] = {}


def _get_workspace_thread_lock(key: str) -> threading.Lock:
    with _WORKSPACE_LOCK_GUARD:
        lock = _WORKSPACE_THREAD_LOCKS.get(key)
        if lock is None:
            lock = threading.Lock()
            _WORKSPACE_THREAD_LOCKS[key] = lock
        return lock


@contextmanager
def _workspace_upgrade_lock(repo: Path):
    """Serialize mutating fleet upgrades per workspace across threads and processes."""
    from synlynk.instructions import _resolve_git_dir

    resolved = repo.resolve()
    if (resolved / ".git").exists():
        lock_dir = _resolve_git_dir(resolved)
    else:
        lock_dir = resolved / ".synlynk"
    lock_dir.mkdir(parents=True, exist_ok=True)
    lock_path = lock_dir / "synlynk-fleet-upgrade.lock"
    key = os.path.realpath(lock_path)

    with _get_workspace_thread_lock(key):
        handle = open(lock_path, "a+", encoding="utf-8")
        try:
            if fcntl is not None:
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            yield lock_path
        finally:
            if fcntl is not None:
                try:
                    fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
                except OSError:
                    pass
            handle.close()


def _inspect_instruction_fences(text: str) -> Optional[str]:
    """Return a skip reason if managed fences are unterminated or use a variant marker."""
    if "<!-- /synlynk:end" in text or "<!-- /synlynk:start" in text:
        return "unsupported marker variant: <!-- /synlynk:end -->"
    if _HASH_MARKER_LINE.search(text):
        return "unsupported marker variant: hash fence"

    in_start = False
    start_count = 0
    in_harness = False
    for line in text.splitlines():
        if "<!-- synlynk:start" in line:
            if not _START_FENCE_LINE.match(line):
                return "malformed synlynk:start fence"
            if in_start:
                return "unterminated synlynk:start fence"
            in_start = True
            start_count += 1
        elif "<!-- synlynk:end" in line:
            if not _END_FENCE_LINE.match(line):
                return "malformed synlynk:end fence"
            if not in_start:
                return "unmatched synlynk:end fence"
            in_start = False
        elif "<!-- synlynk:harness" in line:
            if not _HARNESS_START_LINE.match(line):
                return "malformed synlynk:harness fence"
            if in_harness:
                return "unterminated synlynk:harness fence"
            in_harness = True
        elif "<!-- /synlynk:harness" in line:
            if not _HARNESS_END_LINE.match(line):
                return "malformed /synlynk:harness fence"
            if not in_harness:
                return "unmatched /synlynk:harness fence"
            in_harness = False

    if in_start:
        return "unterminated synlynk:start fence"
    if in_harness:
        return "unterminated synlynk:harness fence"
    if start_count == 0 and "<!-- synlynk:harness" in text:
        return "unsupported marker variant: synlynk:harness without synlynk:start"
    return None


def _human_outside_fences(text: str) -> str:
    """Drop complete managed blocks (and their trailing newline) so human prose can be compared."""
    remaining = text
    while True:
        start = _START_FENCE_LINE.search(remaining)
        if not start:
            return remaining
        end = _END_FENCE_LINE.search(remaining, start.end())
        if not end:
            return text
        end_pos = end.end()
        if remaining[end_pos : end_pos + 2] == "\r\n":
            end_pos += 2
        elif remaining[end_pos : end_pos + 1] == "\n":
            end_pos += 1
        remaining = remaining[: start.start()] + remaining[end_pos:]


def _refresh_fence_text(
    text: str,
    version: str,
    *,
    filename: str = "GROK.md",
    templates: Optional[dict] = None,
) -> tuple[str, str, Optional[str]]:
    """Return ``(updated_text, action, skip_reason)`` for one instruction file."""
    skip_reason = _inspect_instruction_fences(text)
    if skip_reason is not None:
        return text, "skip", skip_reason

    from synlynk.instructions import _build_templates, render_instruction_file_text

    tmpl = templates if templates is not None else _build_templates()
    tool = _FLEET_UPGRADE_TOOLS.get(filename, "fleet-upgrade")
    body = tmpl.get(filename, "")
    has_fence = bool(_START_FENCE_LINE.search(text))
    updated = render_instruction_file_text(
        text,
        tool,
        body,
        marker_style="html",
        version=version,
        append_blank_line=False,
    )
    if updated == text:
        return text, "unchanged", None
    return updated, ("refresh_fence" if has_fence else "insert_fence"), None


def _git_branch(repo: Path) -> str | None:
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--abbrev-ref", "HEAD"],
            cwd=repo,
            check=False,
            capture_output=True,
            text=True,
        )
    except OSError:
        return None
    if result.returncode != 0:
        return None
    return result.stdout.strip() or None


def plan_nondestructive_upgrade(repo_root: str | Path) -> dict:
    """Report fence refreshes for one adopted repo. Does not write or create a ledger."""
    repo = Path(repo_root)
    from synlynk._constants import VERSION
    from synlynk.instructions import _build_templates

    templates = _build_templates()
    changes = []
    skipped = []
    for name in _FLEET_UPGRADE_FILES:
        path = repo / name
        if not path.is_file():
            continue
        original = path.read_text(encoding="utf-8")
        _updated, action, skip_reason = _refresh_fence_text(
            original, VERSION, filename=name, templates=templates
        )
        if action == "skip":
            skipped.append({"path": name, "action": "skip", "reason": skip_reason})
            continue
        if action == "unchanged":
            continue
        changes.append({"path": name, "action": action, "to_version": VERSION})
    branch = _git_branch(repo)
    return {
        "repo": str(repo),
        "dry_run": True,
        "applied": False,
        "would_commit": False,
        "create_ledger": False,
        "branch": branch,
        "refused": branch if branch in _PROTECTED_BRANCHES else None,
        "changes": changes,
        "skipped": skipped,
    }


def _snapshot_files(repo: Path, names: list[str]) -> dict:
    files = {}
    for name in names:
        path = repo / name
        files[name] = path.read_text(encoding="utf-8") if path.is_file() else None
    return {"repo": str(repo), "files": files}


def _write_upgrade_file(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8")


def rollback_nondestructive_upgrade(repo_root: str | Path, manifest: dict) -> None:
    """Restore instruction files captured before an adopted-repo upgrade."""
    repo = Path(repo_root)
    for name, content in (manifest or {}).get("files", {}).items():
        path = repo / name
        if content is None:
            if path.is_file():
                path.unlink()
            continue
        path.write_text(content, encoding="utf-8")


def apply_nondestructive_upgrade(repo_root: str | Path, *, dry_run: bool = True) -> dict:
    """Refresh managed fences in one adopted repo.

    Dry-run reports changes only. Apply never commits, never edits prose outside
    managed fences, and never creates ``state.db``. A failed write restores the
    pre-upgrade bytes. Checkouts of ``main`` or ``master`` are refused.
    """
    repo = Path(repo_root)
    if dry_run:
        plan = plan_nondestructive_upgrade(repo)
        plan["dry_run"] = True
        return plan

    from synlynk._constants import VERSION
    from synlynk.instructions import _build_templates

    with _workspace_upgrade_lock(repo):
        plan = plan_nondestructive_upgrade(repo)
        plan["dry_run"] = False
        if plan["refused"]:
            plan["applied"] = False
            return plan

        templates = _build_templates()
        actions_by_name = {item["path"]: item["action"] for item in plan["changes"]}
        names = [item["path"] for item in plan["changes"]]
        manifest = _snapshot_files(repo, names)
        originals = {
            name: _human_outside_fences(manifest["files"][name] or "")
            for name in names
        }
        try:
            for name in names:
                path = repo / name
                original_text = manifest["files"][name] or ""
                updated, action, skip_reason = _refresh_fence_text(
                    original_text, VERSION, filename=name, templates=templates
                )
                if action == "skip":
                    plan["skipped"].append({"path": name, "action": "skip", "reason": skip_reason})
                    continue
                expected_human = originals[name]
                if (
                    actions_by_name.get(name) == "insert_fence"
                    and expected_human
                    and not expected_human.endswith("\n")
                ):
                    expected_human += "\n"
                if _human_outside_fences(updated) != expected_human:
                    raise RuntimeError(f"human text outside managed fences would change in {name}")
                _write_upgrade_file(path, updated)
        except Exception:
            rollback_nondestructive_upgrade(repo, manifest)
            raise
        plan["applied"] = True
        plan["dry_run"] = False
        plan["rollback"] = manifest
        plan["would_commit"] = False
        plan["create_ledger"] = False
        return plan


def record_matrix_run(conn, run_id: str, results: list[MatrixCellResult]) -> None:
    """Persist matrix cell outcomes into fleet_matrix_runs."""
    ts = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    for r in results:
        conn.execute(
            "INSERT INTO fleet_matrix_runs "
            "(run_id, tier, home, cell, status, detail, cost_usd, ts) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (run_id, r.tier, r.home, r.cell, r.status, r.detail, r.cost_usd, ts),
        )
    conn.commit()
