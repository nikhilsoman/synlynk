"""UX 1.0 field-trial readiness: test plan, journey simulator, nudges, release gate.

Each check returns a structured verdict instead of asserting so the trial
release gate can report *which* readiness input is missing (including a sparse
checkout that simply did not materialize an asset directory).
"""
from __future__ import annotations

import dataclasses
from pathlib import Path
from typing import Optional

REPO_ROOT = Path(__file__).resolve().parents[1]

#: Trial test plan: pytest files exercising the trial surfaces (TUI tips,
#: journey simulator, uxcore reads/writes, scan delta, dispatch nudges,
#: Companion sounding board).
TRIAL_TEST_FILES = (
    "tests/test_ux_journey_map.py",
    "tests/test_ux_nudges.py",
    "tests/test_uxcore_reads.py",
    "tests/test_uxcore_writes.py",
    "tests/test_scan_delta_ux.py",
    "tests/test_dispatch_nudges.py",
    "tests/test_companion_v21.py",
)

JOURNEY_TITLES = (
    "Install / upgrade / migrate",
    "synlynk concepts",
    "Repo onboarding",
    "SDLC-stage governance",
    "Dispatch a task",
    "Approve / kill a running job",
    "Get notified & react",
)

JOURNEY_SURFACES = ("TUI", "Vizor", "Slack")

#: Re-exported so the gate honors the same dismissal id as the producer.
try:
    from synlynk.ux_nudges import TUI_TIP_ID
except Exception:
    TUI_TIP_ID = "ux-tip-tui-watch-live"


@dataclasses.dataclass(frozen=True)
class ReadinessCheck:
    name: str
    ok: bool
    detail: str


@dataclasses.dataclass(frozen=True)
class TrialGateResult:
    ready: bool
    checks: tuple
    summary: str


def _repo_root(repo_root: Optional[Path]) -> Path:
    return Path(repo_root) if repo_root is not None else REPO_ROOT


def check_test_plan(
    repo_root: Optional[Path] = None,
    plan_files: Optional[tuple] = None,
) -> ReadinessCheck:
    """Verify every trial test-plan file exists and defines at least one test."""
    root = _repo_root(repo_root)
    files = plan_files if plan_files is not None else TRIAL_TEST_FILES
    problems = []
    for rel in files:
        path = root / rel
        if not path.is_file():
            problems.append(f"{rel} does not exist")
            continue
        try:
            content = path.read_text(encoding="utf-8")
        except OSError:
            problems.append(f"{rel} is unreadable")
            continue
        if "def test_" not in content:
            problems.append(f"{rel} defines no tests")
    if problems:
        return ReadinessCheck("test plan", False, "; ".join(problems))
    return ReadinessCheck("test plan", True, f"{len(files)} plan files present with tests")


def check_journey_simulator(base_dir: Optional[Path] = None) -> ReadinessCheck:
    """Verify the journey-map simulator assets cover all 7 journeys and 3 surfaces."""
    base = Path(base_dir) if base_dir is not None else REPO_ROOT / "docs" / "brainstorm" / "ux-journey-map"
    map_file = base / "journey-map.html"
    index_file = base / "index.html"
    if not base.is_dir():
        return ReadinessCheck("journey simulator", False, f"{base} does not exist")
    missing_files = [p.name for p in (map_file, index_file) if not p.is_file()]
    if missing_files:
        return ReadinessCheck("journey simulator", False, f"missing: {', '.join(missing_files)}")
    try:
        map_content = map_file.read_text(encoding="utf-8")
        index_content = index_file.read_text(encoding="utf-8")
    except OSError:
        return ReadinessCheck("journey simulator", False, "simulator assets are unreadable")
    problems = []
    for title in JOURNEY_TITLES:
        if title not in map_content:
            problems.append(f"journey '{title}' missing from journey-map.html")
        if title not in index_content:
            problems.append(f"journey '{title}' missing from index.html")
    for surface in JOURNEY_SURFACES:
        if surface not in map_content:
            problems.append(f"surface '{surface}' missing from journey-map.html")
    for token in ("https://cdn.tailwindcss.com", "Space Grotesk", "Plus Jakarta Sans", "Fira Code"):
        if token not in map_content:
            problems.append(f"'{token}' missing from journey-map.html")
    if "journey-map.html" not in index_content:
        problems.append("index.html does not link journey-map.html")
    if problems:
        return ReadinessCheck("journey simulator", False, "; ".join(problems))
    return ReadinessCheck("journey simulator", True, f"{len(JOURNEY_TITLES)} journeys x {len(JOURNEY_SURFACES)} surfaces verified")


def _live_nudges_config() -> Optional[dict]:
    try:
        from synlynk import load_config

        config = load_config()
    except Exception:
        return None
    if not isinstance(config, dict):
        return None
    nudges = config.get("nudges", {})
    return nudges if isinstance(nudges, dict) else None


def check_nudges(nudges_config: Optional[dict] = None) -> ReadinessCheck:
    """Verify the nudge engine is wired and enabled (dismissal is a user choice, not unreadiness)."""
    try:
        from synlynk.ux_nudges import pending_ux_tip
        from synlynk import companion as _companion

        wired = callable(pending_ux_tip) and bool(_companion.RELATIONSHIP_STAGES)
    except Exception as exc:
        return ReadinessCheck("nudges", False, f"nudge engine not importable: {exc}")
    if not wired:
        return ReadinessCheck("nudges", False, "nudge engine is not wired")
    config = nudges_config if nudges_config is not None else _live_nudges_config()
    if config is None:
        return ReadinessCheck("nudges", False, "could not determine nudge config")
    enabled = config.get("enabled", True)
    if enabled is not True:
        return ReadinessCheck("nudges", False, "nudges disabled in config")
    return ReadinessCheck("nudges", True, "nudge engine wired and enabled")


def trial_gate(
    repo_root: Optional[Path] = None,
    journey_dir: Optional[Path] = None,
    nudges_config: Optional[dict] = None,
) -> TrialGateResult:
    """Combine the trial readiness checks into a go/no-go release verdict."""
    checks = (
        check_test_plan(repo_root=repo_root),
        check_journey_simulator(base_dir=journey_dir),
        check_nudges(nudges_config=nudges_config),
    )
    failed = [check for check in checks if not check.ok]
    if failed:
        summary = "NO-GO: " + "; ".join(f"{check.name}: {check.detail}" for check in failed)
        return TrialGateResult(False, checks, summary)
    return TrialGateResult(True, checks, "GO: test plan, journey simulator, and nudges all ready")
