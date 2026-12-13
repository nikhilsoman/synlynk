import json
import pathlib

from synlynk import dispatch, policy
from synlynk import costs


ROOT = pathlib.Path(__file__).resolve().parent.parent


def test_muse_dispatch_flags_pin_default_model_when_none_given():
    flags = dispatch._muse_dispatch_flags([])
    assert "--model" in flags
    assert flags[flags.index("--model") + 1] == "muse-spark-1.3"
    assert "--json" in flags and "--approval-mode" in flags


def test_muse_dispatch_flags_respect_explicit_model():
    flags = dispatch._muse_dispatch_flags(["--model", "muse-wonder-1.0"])
    assert flags.count("--model") == 1
    assert flags[flags.index("--model") + 1] == "muse-wonder-1.0"


def test_muse_cost_model_uses_model_flag_when_stream_has_no_model():
    assert costs.extract_model_version(
        '{"type":"model.completed","usage":{"input_tokens":1,"output_tokens":1}}',
        agent="muse",
        cli_args=["muse", "exec", "--model", "muse-wonder-1.0"],
    ) == "muse-wonder-1.0"


def test_muse_dispatch_cost_uses_job_resolved_model(project_dir, monkeypatch):
    import synlynk as sl
    from synlynk import jobs

    routing = dispatch.resolve_dispatch_model(
        "muse",
        "implement the requested change",
        model="muse-ember-1.1",
        repo_root=str(project_dir),
    )
    job_id = "job-muse-ember-cost"
    conn = sl._get_db()
    conn.execute(
        "INSERT INTO daemon_jobs "
        "(job_id, agent, actual_harness, task, status, priority, depends_on, "
        "enqueued_at, requested_model, resolved_model) "
        "VALUES (?, 'muse', 'muse', 'implement', 'done', 5, '[]', ?, ?, ?)",
        (
            job_id,
            "2026-12-12T00:00:00",
            routing["requested_model"],
            routing["resolved_model"],
        ),
    )
    conn.commit()
    monkeypatch.setattr(sl, "_load_agent_profile", lambda _agent: {"model": "muse-spark"})
    monkeypatch.setattr(sl, "_is_migrated", lambda: True)
    monkeypatch.setattr(sl, "_generate_costs_md", lambda: None)
    monkeypatch.setattr(sl, "_dr_sync", lambda _name: None)

    written = jobs._ensure_daemon_job_cost_entry(
        job_id,
        "muse",
        None,
        '{"type":"model.completed","usage":{"input_tokens":1,"output_tokens":1}}',
        conn=conn,
    )
    row = conn.execute(
        "SELECT model FROM cost_entries WHERE job_id=?", (job_id,)
    ).fetchone()
    missing_reason = conn.execute(
        "SELECT cost_missing_reason FROM daemon_jobs WHERE job_id=?", (job_id,)
    ).fetchone()[0]
    conn.close()

    assert written is True, missing_reason
    stored_model = row[0]
    assert stored_model == "muse-ember-1.1"


def test_muse_permission_profile_denies_merge_and_binding_reviews():
    profile = policy.get_role_permission_profile("muse")
    denied = " ".join(profile.get("prohibited", []))
    assert "gh pr merge" in denied
    assert "gh pr review --approve" in denied
    assert "gh pr review --request-changes" in denied
    allowed = " ".join(profile.get("allowed_tools", []))
    assert "synlynk pr check" in allowed and "synlynk gh --role" in allowed


def test_agents_muse_json_model_matches_pinned_default():
    data = json.loads((ROOT / ".agents" / "muse.json").read_text())
    assert data["model"] == "muse-spark-1.3"


def test_muse_has_nonzero_dispatch_capacity():
    from synlynk.status import TIER1_CAPACITY

    cap = TIER1_CAPACITY["muse"]
    assert all(isinstance(cap[k], int) and cap[k] > 0 for k in (
        "ctx_window_tokens", "read_budget_tokens", "write_budget_tokens", "tool_budget_count"))
