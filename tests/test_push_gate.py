"""Tests for merge_authority.push_gate policy and role-token push gating (gh:#6313)."""

from __future__ import annotations

import json
import sqlite3
import subprocess
from pathlib import Path

import pytest


def _write_repo_policy(repo: Path, overrides: dict) -> None:
    policy_dir = repo / ".synlynk"
    policy_dir.mkdir(parents=True, exist_ok=True)
    (policy_dir / "policy.json").write_text(
        json.dumps({"schema_version": 1, "repo_id": "test", "overrides": overrides}),
        encoding="utf-8",
    )


def _init_repo_with_bare_remote(tmp_path: Path, branch: str = "dispatch/codex/job-123") -> tuple[Path, Path, str]:
    remote = tmp_path / "remote.git"
    subprocess.run(["git", "init", "--bare", str(remote)], check=True, capture_output=True)

    repo = tmp_path / "repo"
    subprocess.run(["git", "init", "-b", "main", str(repo)], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.email", "dev@example.com"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.name", "Dev"], check=True, capture_output=True)
    (repo / "README.md").write_text("seed\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "README.md"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-m", "seed"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(repo), "remote", "add", "origin", str(remote)], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(repo), "push", "-u", "origin", "main"], check=True, capture_output=True)

    if branch != "main":
        subprocess.run(["git", "-C", str(repo), "checkout", "-b", branch], check=True, capture_output=True)
        (repo / "work.txt").write_text(f"work on {branch}\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(repo), "add", "work.txt"], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(repo), "commit", "-m", f"feat: work on {branch}"], check=True, capture_output=True)

    head_sha = subprocess.check_output(["git", "-C", str(repo), "rev-parse", "HEAD"], text=True).strip()
    return repo, remote, head_sha


# ---------------------------------------------------------------------------
# 1. Policy loader & .synlynk/policy.json
# ---------------------------------------------------------------------------


def test_repo_policy_json_sets_push_gate_merge():
    repo_root = Path(__file__).resolve().parent.parent
    raw = json.loads((repo_root / ".synlynk" / "policy.json").read_text(encoding="utf-8"))
    assert raw["overrides"]["merge_authority"]["push_gate"] == "merge"


def test_policy_loader_defaults_push_gate_to_push_when_absent(tmp_path, monkeypatch):
    from synlynk.policy import DEFAULT_WORKSPACE_POLICY, get_push_gate, load_policy

    monkeypatch.setenv("HOME", str(tmp_path))
    repo = tmp_path / "repo"
    repo.mkdir()

    assert DEFAULT_WORKSPACE_POLICY["defaults"]["merge_authority"]["push_gate"] == "push"
    policy = load_policy(repo_path=str(repo), workspace_name="default")
    assert policy["merge_authority"]["push_gate"] == "push"
    assert get_push_gate(repo_path=str(repo), workspace_name="default") == "push"


def test_policy_loader_reads_push_gate_merge_without_allowing_can_merge_override(tmp_path, monkeypatch):
    from synlynk.policy import get_push_gate, load_policy

    monkeypatch.setenv("HOME", str(tmp_path))
    repo = tmp_path / "repo"
    _write_repo_policy(
        repo,
        {
            "merge_authority": {
                "can_merge": ["dev"],
                "push_gate": "merge",
            }
        },
    )

    policy = load_policy(repo_path=str(repo), workspace_name="default")
    assert policy["merge_authority"]["push_gate"] == "merge"
    assert policy["merge_authority"]["can_merge"] == ["qa"]
    assert get_push_gate(repo_path=str(repo), workspace_name="default") == "merge"


def test_policy_loader_falls_back_to_push_on_invalid_push_gate(tmp_path, monkeypatch):
    from synlynk.policy import get_push_gate, load_policy

    monkeypatch.setenv("HOME", str(tmp_path))
    repo = tmp_path / "repo"
    _write_repo_policy(repo, {"merge_authority": {"push_gate": "invalid-mode"}})

    policy = load_policy(repo_path=str(repo), workspace_name="default")
    assert policy["merge_authority"]["push_gate"] == "push"
    assert get_push_gate(repo_path=str(repo), workspace_name="default") == "push"


# ---------------------------------------------------------------------------
# 2. Default "push" mode vs "merge" mode gating
# ---------------------------------------------------------------------------


def test_default_push_gate_refuses_dispatch_branch_without_owner_approval(tmp_path, monkeypatch):
    from synlynk.push_gate import PushRefusedError, push_with_role_token

    monkeypatch.setenv("HOME", str(tmp_path))
    repo, remote, _ = _init_repo_with_bare_remote(tmp_path, branch="dispatch/codex/job-101")
    monkeypatch.chdir(repo)

    with pytest.raises(PushRefusedError, match="owner-approval"):
        push_with_role_token(
            "dev",
            "dispatch/codex/job-101",
            repo_path=str(repo),
            token="ghs_secret_token_default",
        )

    remote_refs = subprocess.check_output(
        ["git", "--git-dir", str(remote), "show-ref"], text=True
    )
    assert "dispatch/codex/job-101" not in remote_refs


def test_default_push_gate_allows_dispatch_branch_with_owner_approval(tmp_path, monkeypatch):
    from synlynk.push_gate import push_with_role_token

    monkeypatch.setenv("HOME", str(tmp_path))
    repo, remote, head_sha = _init_repo_with_bare_remote(tmp_path, branch="dispatch/codex/job-102")
    monkeypatch.chdir(repo)

    result = push_with_role_token(
        "dev",
        "dispatch/codex/job-102",
        repo_path=str(repo),
        owner_approved=True,
        token="ghs_secret_token_approved",
    )

    assert result.returncode == 0
    assert result.push_gate == "push"
    remote_sha = subprocess.check_output(
        ["git", "--git-dir", str(remote), "rev-parse", "refs/heads/dispatch/codex/job-102"],
        text=True,
    ).strip()
    assert remote_sha == head_sha


@pytest.mark.parametrize(
    "branch",
    [
        "dispatch/agy/job-201",
        "chore/cleanup-1",
        "fix/bug-42",
        "feat/policy-push-gate",
    ],
)
def test_merge_mode_allows_work_branches_without_owner_approval(tmp_path, monkeypatch, branch):
    from synlynk.push_gate import push_with_role_token

    monkeypatch.setenv("HOME", str(tmp_path))
    repo, remote, head_sha = _init_repo_with_bare_remote(tmp_path, branch=branch)
    _write_repo_policy(repo, {"merge_authority": {"push_gate": "merge"}})
    monkeypatch.chdir(repo)

    result = push_with_role_token(
        "dev",
        branch,
        repo_path=str(repo),
        token="ghs_secret_token_merge",
    )

    assert result.returncode == 0
    assert result.push_gate == "merge"
    assert result.branch == branch
    assert result.head_sha == head_sha
    remote_sha = subprocess.check_output(
        ["git", "--git-dir", str(remote), "rev-parse", f"refs/heads/{branch}"],
        text=True,
    ).strip()
    assert remote_sha == head_sha


@pytest.mark.parametrize(
    "target_ref",
    [
        "main",
        "refs/heads/main",
        "HEAD:main",
        "HEAD:refs/heads/main",
        "master",
        "refs/tags/v1.0.0",
        "release/1.0.0",
    ],
)
def test_merge_mode_refuses_main_and_protected_refs_regardless(tmp_path, monkeypatch, target_ref):
    from synlynk.push_gate import PushRefusedError, push_with_role_token

    monkeypatch.setenv("HOME", str(tmp_path))
    repo, _, _ = _init_repo_with_bare_remote(tmp_path, branch="dispatch/codex/job-protected")
    _write_repo_policy(repo, {"merge_authority": {"push_gate": "merge"}})
    monkeypatch.chdir(repo)

    with pytest.raises(PushRefusedError, match="refused"):
        push_with_role_token(
            "dev",
            target_ref,
            repo_path=str(repo),
            owner_approved=True,
            token="ghs_secret_token_protected",
        )


@pytest.mark.parametrize(
    "branch_arg,force_flag,extra_args",
    [
        ("dispatch/codex/job-force", True, ()),
        ("dispatch/codex/job-force", False, ("--force",)),
        ("dispatch/codex/job-force", False, ("-f",)),
        ("dispatch/codex/job-force", False, ("--force-with-lease",)),
        ("+dispatch/codex/job-force", False, ()),
        ("HEAD:+refs/heads/feat/force", False, ()),
    ],
)
def test_merge_mode_refuses_force_push_regardless(
    tmp_path, monkeypatch, branch_arg, force_flag, extra_args
):
    from synlynk.push_gate import PushRefusedError, push_with_role_token

    monkeypatch.setenv("HOME", str(tmp_path))
    repo, _, _ = _init_repo_with_bare_remote(tmp_path, branch="dispatch/codex/job-force")
    _write_repo_policy(repo, {"merge_authority": {"push_gate": "merge"}})
    monkeypatch.chdir(repo)

    with pytest.raises(PushRefusedError, match="force"):
        push_with_role_token(
            "dev",
            branch_arg,
            repo_path=str(repo),
            force=force_flag,
            push_args=extra_args,
            owner_approved=True,
            token="ghs_secret_token_force",
        )


# ---------------------------------------------------------------------------
# 3. Audit event contents & token redaction
# ---------------------------------------------------------------------------


def test_role_token_push_emits_telemetry_audit_event_without_token(tmp_path, monkeypatch):
    from synlynk.push_gate import push_with_role_token

    monkeypatch.setenv("HOME", str(tmp_path))
    repo, _, head_sha = _init_repo_with_bare_remote(tmp_path, branch="dispatch/agy/job-audit-1")
    _write_repo_policy(repo, {"merge_authority": {"push_gate": "merge"}})
    monkeypatch.chdir(repo)

    secret = "ghs_super_secret_role_token_never_log_me"
    result = push_with_role_token(
        "dev",
        "dispatch/agy/job-audit-1",
        repo_path=str(repo),
        token=secret,
    )

    assert result.audited is True
    telemetry_path = repo / ".synlynk" / "telemetry.json"
    assert telemetry_path.exists()
    raw_text = telemetry_path.read_text(encoding="utf-8")
    assert secret not in raw_text

    events = json.loads(raw_text)
    push_events = [e for e in events if e.get("type") == "role_token_push"]
    assert len(push_events) == 1
    ev = push_events[0]
    assert ev["role"] == "dev"
    assert ev["branch"] == "dispatch/agy/job-audit-1"
    assert ev["head_sha"] == head_sha
    assert "ghs_" not in json.dumps(ev)
    assert not any("token" in k.lower() for k in ev.keys())


def test_role_token_push_falls_back_to_events_table_when_telemetry_dir_absent(tmp_path, monkeypatch):
    import synlynk
    from synlynk.push_gate import push_with_role_token

    monkeypatch.setenv("HOME", str(tmp_path))
    repo, _, head_sha = _init_repo_with_bare_remote(tmp_path, branch="feat/events-fallback")
    # Put policy in workspace policy for slug "repo" (not repo/.synlynk/) so repo/.synlynk/ does not exist.
    ws_policy = tmp_path / ".synlynk" / "workspaces" / "repo" / "policy.json"
    ws_policy.parent.mkdir(parents=True, exist_ok=True)
    ws_policy.write_text(
        json.dumps({"schema_version": 1, "defaults": {"merge_authority": {"push_gate": "merge"}}}),
        encoding="utf-8",
    )
    monkeypatch.chdir(repo)
    assert not (repo / ".synlynk").exists()

    secret = "ghs_secret_events_fallback_token"
    result = push_with_role_token(
        "dev",
        "feat/events-fallback",
        repo_path=str(repo),
        token=secret,
    )

    assert result.audited is True
    conn = sqlite3.connect(synlynk.DB_PATH)
    rows = conn.execute(
        "SELECT event_type, payload_json, emitted_by FROM events WHERE event_type='role_token_push'"
    ).fetchall()
    conn.close()
    assert len(rows) == 1
    event_type, payload_json, emitted_by = rows[0]
    assert event_type == "role_token_push"
    assert secret not in payload_json
    payload = json.loads(payload_json)
    assert payload["role"] == "dev"
    assert payload["branch"] == "feat/events-fallback"
    assert payload["head_sha"] == head_sha
    assert not any("token" in k.lower() for k in payload.keys())


def test_merge_mode_refuses_non_work_branch_without_owner_approval(tmp_path, monkeypatch):
    from synlynk.push_gate import PushRefusedError, push_with_role_token

    monkeypatch.setenv("HOME", str(tmp_path))
    repo, _, _ = _init_repo_with_bare_remote(tmp_path, branch="experiment/unapproved")
    _write_repo_policy(repo, {"merge_authority": {"push_gate": "merge"}})
    monkeypatch.chdir(repo)

    with pytest.raises(PushRefusedError, match="owner-approval"):
        push_with_role_token(
            "dev",
            "experiment/unapproved",
            repo_path=str(repo),
            token="ghs_secret_nonwork",
        )


def test_role_token_push_fails_closed_without_role_token_even_with_host_auth(tmp_path, monkeypatch):
    from synlynk.push_gate import PushRefusedError, push_with_role_token

    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("SYNLYNK_GH_WRITE_ALLOW_HOST_AUTH", "1")
    repo, _, _ = _init_repo_with_bare_remote(tmp_path, branch="dispatch/codex/job-notoken")
    _write_repo_policy(repo, {"merge_authority": {"push_gate": "merge"}})
    monkeypatch.setattr("synlynk.push_gate._resolve_role_token", lambda role: None)
    monkeypatch.chdir(repo)

    with pytest.raises(PushRefusedError, match="no role-scoped GitHub App token"):
        push_with_role_token("dev", "dispatch/codex/job-notoken", repo_path=str(repo))


def test_push_with_role_token_masks_token_in_stderr(tmp_path, monkeypatch):
    import synlynk.push_gate as pg

    monkeypatch.setenv("HOME", str(tmp_path))
    repo, _, _ = _init_repo_with_bare_remote(tmp_path, branch="dispatch/codex/job-redact")
    _write_repo_policy(repo, {"merge_authority": {"push_gate": "merge"}})
    monkeypatch.chdir(repo)

    secret = "ghs_leak_in_stderr_987654321"
    monkeypatch.setattr(
        pg.subprocess,
        "run",
        lambda cmd, **kw: subprocess.CompletedProcess(
            cmd, 1, stdout=f"out {secret}", stderr=f"fatal: https://x-access-token:{secret}@github.com/o/r"
        ),
    )

    result = pg.push_with_role_token("dev", "dispatch/codex/job-redact", repo_path=str(repo), token=secret)
    assert result.returncode == 1
    assert secret not in result.stdout
    assert secret not in result.stderr
    assert "[REDACTED]" in result.stderr


def test_jobs_push_worktree_refuses_main_and_audits_role_push(tmp_path, monkeypatch):
    import synlynk.jobs as jobs_mod

    monkeypatch.setenv("HOME", str(tmp_path))
    repo, _, head_sha = _init_repo_with_bare_remote(tmp_path, branch="dispatch/agy/job-jobs-1")
    _write_repo_policy(repo, {"merge_authority": {"push_gate": "merge"}})
    monkeypatch.chdir(repo)

    assert jobs_mod._push_worktree_branch_if_needed(
        str(repo), "main", {}, force_push=True, env={"GH_TOKEN": "ghs_role_tok"}
    ) is False

    secret = "ghs_jobs_role_token_123456"
    assert jobs_mod._push_worktree_branch_if_needed(
        str(repo),
        "dispatch/agy/job-jobs-1",
        {"commits_ahead": 1},
        force_push=True,
        env={"GH_TOKEN": secret, "SYNLYNK_GH_ROLE": "dev", "PATH": "/usr/bin:/bin"},
    ) is True

    telemetry_path = repo / ".synlynk" / "telemetry.json"
    raw = telemetry_path.read_text(encoding="utf-8")
    assert secret not in raw
    events = json.loads(raw)
    assert events[-1]["type"] == "role_token_push"
    assert events[-1]["role"] == "dev"
    assert events[-1]["branch"] == "dispatch/agy/job-jobs-1"
    assert events[-1]["head_sha"] == head_sha


@pytest.mark.parametrize(
    "extra_args",
    [
        ("HEAD:main",),
        ("HEAD:refs/heads/main",),
        (":main",),
        (":branch",),
        ("+branch",),
        ("HEAD:+branch",),
        ("--", "HEAD:main"),
        ("--", ":main"),
        ("--", ":branch"),
        ("--", "+branch"),
        ("--", "HEAD:+feat/force"),
        ("--", "-f"),
        ("-- HEAD:main",),
    ],
)
def test_push_args_extra_refspecs_and_double_dash_are_refused(tmp_path, monkeypatch, extra_args):
    from synlynk.push_gate import PushRefusedError, push_with_role_token

    monkeypatch.setenv("HOME", str(tmp_path))
    repo, remote, _ = _init_repo_with_bare_remote(tmp_path, branch="feat/primary-valid")
    _write_repo_policy(repo, {"merge_authority": {"push_gate": "merge"}})
    monkeypatch.chdir(repo)

    with pytest.raises(PushRefusedError, match="refused"):
        push_with_role_token(
            "dev",
            "feat/primary-valid",
            repo_path=str(repo),
            push_args=extra_args,
            owner_approved=True,
            token="ghs_secret_extra_refspec",
        )

    remote_refs = subprocess.check_output(
        ["git", "--git-dir", str(remote), "show-ref"], text=True
    )
    assert "feat/primary-valid" not in remote_refs


def test_push_args_non_work_branch_after_double_dash_refused_without_owner_approval(tmp_path, monkeypatch):
    from synlynk.push_gate import PushRefusedError, push_with_role_token

    monkeypatch.setenv("HOME", str(tmp_path))
    repo, _, _ = _init_repo_with_bare_remote(tmp_path, branch="feat/primary-valid")
    _write_repo_policy(repo, {"merge_authority": {"push_gate": "merge"}})
    monkeypatch.chdir(repo)

    with pytest.raises(PushRefusedError, match="owner-approval"):
        push_with_role_token(
            "dev",
            "feat/primary-valid",
            repo_path=str(repo),
            push_args=("--", "experiment/unapproved"),
            token="ghs_secret_extra_nonwork",
        )


def test_jobs_push_worktree_refuses_branch_outside_allowed_prefixes(tmp_path, monkeypatch):
    import synlynk.jobs as jobs_mod

    monkeypatch.setenv("HOME", str(tmp_path))
    repo, remote, _ = _init_repo_with_bare_remote(tmp_path, branch="experiment/outside-prefix")
    _write_repo_policy(repo, {"merge_authority": {"push_gate": "merge"}})
    monkeypatch.chdir(repo)

    assert jobs_mod._push_worktree_branch_if_needed(
        str(repo),
        "experiment/outside-prefix",
        {"commits_ahead": 1},
        force_push=True,
        env={"GH_TOKEN": "ghs_jobs_outside_prefix", "SYNLYNK_GH_ROLE": "dev", "PATH": "/usr/bin:/bin"},
    ) is False

    remote_refs = subprocess.check_output(
        ["git", "--git-dir", str(remote), "show-ref"], text=True
    )
    assert "experiment/outside-prefix" not in remote_refs


def test_jobs_push_worktree_refuses_under_default_push_gate(tmp_path, monkeypatch):
    import synlynk.jobs as jobs_mod

    monkeypatch.setenv("HOME", str(tmp_path))
    repo, remote, _ = _init_repo_with_bare_remote(tmp_path, branch="feat/no-merge-policy")
    monkeypatch.chdir(repo)

    assert jobs_mod._push_worktree_branch_if_needed(
        str(repo),
        "feat/no-merge-policy",
        {"commits_ahead": 1},
        force_push=True,
        env={"GH_TOKEN": "ghs_jobs_default_push_gate", "SYNLYNK_GH_ROLE": "dev", "PATH": "/usr/bin:/bin"},
    ) is False

    remote_refs = subprocess.check_output(
        ["git", "--git-dir", str(remote), "show-ref"], text=True
    )
    assert "feat/no-merge-policy" not in remote_refs


def test_gh_role_push_as_role_refuses_extra_push_args_refspec(tmp_path, monkeypatch):
    from synlynk.gh_role import push_as_role
    from synlynk.push_gate import PushRefusedError

    monkeypatch.setenv("HOME", str(tmp_path))
    repo, _, _ = _init_repo_with_bare_remote(tmp_path, branch="feat/gh-role-extra")
    _write_repo_policy(repo, {"merge_authority": {"push_gate": "merge"}})
    monkeypatch.chdir(repo)

    with pytest.raises(PushRefusedError, match="refused"):
        push_as_role(
            "dev",
            "feat/gh-role-extra",
            repo_path=str(repo),
            push_args=("--", "HEAD:main"),
            owner_approved=True,
        )

