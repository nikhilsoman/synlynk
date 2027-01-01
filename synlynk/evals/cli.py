"""CLI command handlers for ``synlynk eval {collect,report,promotion,health}``."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import asdict
from typing import Any

from synlynk.evals.collect import collect_trace
from synlynk.evals.graders import metric_health
from synlynk.evals.monitor import eval_report_data, promotion_report


def cmd_eval_collect(
    conn: sqlite3.Connection,
    *,
    json_output: bool = False,
) -> int:
    counts = collect_trace(conn)
    if json_output:
        print(json.dumps(counts, indent=2))
    else:
        total = sum(counts.values())
        print(f"Collected {total} eval trace/change event(s):")
        for source, count in counts.items():
            print(f"  {source}: {count}")
    return 0


def cmd_eval_report(
    conn: sqlite3.Connection,
    *,
    story_id: str | None = None,
    window: str = "28d",
    json_output: bool = False,
) -> int:
    report = eval_report_data(conn, story_id=story_id, window=window)
    if json_output:
        print(json.dumps(report, indent=2))
        return 0

    scope = f"story {story_id}" if story_id else f"window {window}"
    print(f"Continuous Eval Report ({scope}, observe-only)")
    d = report["dwell"]
    print(
        f"  Dwell (n={d['n']}, confidence={d['confidence']}, "
        f"paired_escape_rate={d['data']['paired_escape_rate']}):"
    )
    print(
        f"    queue median={d['data']['queue_seconds']['median']}s "
        f"p90={d['data']['queue_seconds']['p90']}s | "
        f"active median={d['data']['active_seconds']['median']}s "
        f"p90={d['data']['active_seconds']['p90']}s"
    )
    for stage, stats in d["data"]["stages"].items():
        print(
            f"    stage {stage}: n={stats['count']} "
            f"median={stats['median']:.1f}s p90={stats['p90']:.1f}s"
        )
    lp = report["loops"]
    print(
        f"  Loops (n={lp['n']}, confidence={lp['confidence']}): "
        f"happy_path_share={lp['data']['happy_path_share']} "
        f"changes_requested={lp['data']['total_changes_requested']} "
        f"update_branch={lp['data']['total_update_branch']} "
        f"retries={lp['data']['total_retries']}"
    )
    au = report["autonomy"]
    print(
        f"  Autonomy (n={au['n']}, confidence={au['confidence']}): "
        f"unattended_share={au['data']['unattended_share']} "
        f"autonomous_fraction={au['data']['autonomous_fraction']} "
        f"unknown_share={au['data']['unknown_share']}"
    )
    if report["shifts"]:
        print(f"  Window shifts flagged: {len(report['shifts'])}")
    return 0


def _print_promotion_entry(entry: dict[str, Any]) -> None:
    print(
        f"  [{entry['kind']}:{entry['subject']}] recommendation={entry['recommendation']} "
        f"(confidence={entry['confidence']}, advisory-only)"
    )
    print(f"    reason: {entry['reason']}")
    if entry["shortfalls"]:
        print(f"    shortfalls: {'; '.join(entry['shortfalls'])}")


def cmd_eval_promotion(
    conn: sqlite3.Connection,
    *,
    gate: str | None = None,
    role: str | None = None,
    window: str | None = None,
    json_output: bool = False,
) -> int:
    report = promotion_report(conn, gate=gate, role=role, window=window)
    if json_output:
        print(json.dumps(report, indent=2))
        return 0

    print("Continuous Eval Promotion Report (advisory only; changes nothing)")
    if "recommendation" in report:
        _print_promotion_entry(report)
    else:
        for entry in report.get("gates", []):
            _print_promotion_entry(entry)
        for entry in report.get("roles", []):
            _print_promotion_entry(entry)
    return 0


def cmd_eval_health(
    conn: sqlite3.Connection,
    *,
    json_output: bool = False,
) -> int:
    res = metric_health(conn)
    payload = asdict(res)
    if json_output:
        print(json.dumps(payload, indent=2))
        return 0

    print(f"Continuous Eval Metric Health (confidence={res.confidence})")
    for name, info in res.data["metrics"].items():
        status = "INELIGIBLE" if info["ineligible"] else "eligible"
        reasons = f" ({', '.join(info['reasons'])})" if info["reasons"] else ""
        print(
            f"  {name}: {status} rows={info['row_count']} "
            f"non_null={info.get('non_null_rate')} non_zero={info.get('non_zero_rate')}{reasons}"
        )
    return 0
