import os
import shutil
import subprocess


def _git(repo, *args):
    return subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, text=True, check=True
    )


def _job_worktree(repo, name="dispatch/codex/noop"):
    path = repo / "worktrees" / name.rsplit("/", 1)[-1]
    path.parent.mkdir(parents=True, exist_ok=True)
    _git(repo, "worktree", "add", "-b", name, str(path), "HEAD")
    _git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
    return path


def test_main_based_fallback_removes_worktree_and_keeps_branch(git_worktree_repo):
    import synlynk.jobs as jobs

    repo = git_worktree_repo
    path = _job_worktree(repo)
    base = _git(path, "rev-parse", "HEAD").stdout.strip()
    _git(repo, "commit", "--allow-empty", "-m", "main advanced")
    _git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
    _git(path, "reset", "--hard", "origin/main")
    assert _git(path, "rev-parse", "HEAD").stdout.strip() != base
    job = {"id": "job-noop", "worktree_path": str(path),
           "worktree_branch": "dispatch/codex/noop", "base_sha": base}

    assert jobs._cleanup_noop_worktree(job) is True
    assert not path.exists()
    assert subprocess.run(
        ["git", "-C", str(repo), "show-ref", "--verify", "refs/heads/dispatch/codex/noop"],
        capture_output=True,
    ).returncode == 0


def test_completed_noop_job_calls_worktree_cleanup(monkeypatch):
    import synlynk.jobs as jobs

    calls = []
    monkeypatch.setattr(jobs, "_cleanup_noop_worktree", lambda job: calls.append(job))
    monkeypatch.setattr(jobs, "_job_has_real_work_landed", lambda state: False)

    jobs._finalize_completed_worktree_job({"id": "job-noop"}, {"dirty": False})

    assert calls == [{"id": "job-noop"}]


def test_noop_cleanup_copies_log_before_removing_worktree(git_worktree_repo, tmp_path, monkeypatch):
    import synlynk.daemon as daemon
    import synlynk.jobs as jobs

    repo = git_worktree_repo
    path = _job_worktree(repo)
    log_dir = path / ".synlynk" / "logs"
    log_dir.mkdir(parents=True)
    log_path = log_dir / "job-noop.log"
    log_path.write_text("merge log\n", encoding="utf-8")
    exit_path = log_dir / "job-noop.log.exit"
    exit_path.write_text("0\n", encoding="utf-8")
    central = tmp_path / "central"
    monkeypatch.setattr(jobs, "_pkg", lambda name: None)
    monkeypatch.setattr(
        daemon,
        "_daemon_state_path",
        lambda *parts, workspace_root=None: str(central.joinpath(*parts)),
    )
    job = {
        "id": "job-noop",
        "worktree_path": str(path),
        "worktree_branch": "dispatch/codex/noop",
        "log_file": str(log_path),
        "base_sha": _git(path, "rev-parse", "HEAD").stdout.strip(),
    }

    assert jobs._cleanup_noop_worktree(job) is True
    assert not path.exists()
    assert (central / "logs" / "job-noop.log").read_text(encoding="utf-8") == "merge log\n"
    assert (central / "logs" / "job-noop.log.exit").read_text(encoding="utf-8") == "0\n"


def test_noop_cleanup_imports_shutil_for_isolated_job_module(git_worktree_repo, tmp_path, monkeypatch):
    import synlynk.daemon as daemon
    import synlynk.jobs as jobs

    repo = git_worktree_repo
    path = _job_worktree(repo)
    log_dir = path / ".synlynk" / "logs"
    log_dir.mkdir(parents=True)
    log_path = log_dir / "job-noop.log"
    log_path.write_text("merge log\n", encoding="utf-8")
    central = tmp_path / "central"
    monkeypatch.delitem(jobs.__dict__, "shutil", raising=False)
    monkeypatch.setattr(jobs, "_pkg", lambda name: None)
    monkeypatch.setattr(
        daemon,
        "_daemon_state_path",
        lambda *parts, workspace_root=None: str(central.joinpath(*parts)),
    )
    job = {
        "id": "job-noop",
        "worktree_path": str(path),
        "worktree_branch": "dispatch/codex/noop",
        "log_file": str(log_path),
        "base_sha": _git(path, "rev-parse", "HEAD").stdout.strip(),
    }

    assert jobs._cleanup_noop_worktree(job) is True


def test_noop_cleanup_removes_worktree_when_log_copy_fails(git_worktree_repo, monkeypatch):
    """gh:#6168: a failed log-preservation copy must not block the worktree
    removal or fail the job (unlike the old inline copy, which returned False)."""
    import synlynk.jobs as jobs

    repo = git_worktree_repo
    path = _job_worktree(repo)
    log_dir = path / ".synlynk" / "logs"
    log_dir.mkdir(parents=True)
    log_path = log_dir / "job-noop.log"
    log_path.write_text("merge log\n", encoding="utf-8")

    def _boom(*args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(shutil, "copy2", _boom, raising=False)
    job = {
        "id": "job-noop",
        "worktree_path": str(path),
        "worktree_branch": "dispatch/codex/noop",
        "log_file": str(log_path),
        "base_sha": _git(path, "rev-parse", "HEAD").stdout.strip(),
    }

    assert jobs._cleanup_noop_worktree(job) is True
    assert not path.exists()
    assert "log_file_durable" not in job


def test_preserve_job_log_copy_failure_returns_none(tmp_path, monkeypatch):
    """The shared helper itself must swallow a copy failure and return None."""
    import synlynk.jobs as jobs

    worktree = tmp_path / "wt"
    log_dir = worktree / ".synlynk" / "logs"
    log_dir.mkdir(parents=True)
    (log_dir / "job-x.log").write_text("raw\n", encoding="utf-8")

    def _boom(*args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(shutil, "copy2", _boom, raising=False)

    result = jobs._preserve_job_log_before_worktree_removal(
        str(worktree), "job-x", repo_root=str(tmp_path / "main"),
    )
    assert result is None


def test_preserve_job_log_rejects_traversal_job_id(tmp_path):
    """gh:#6170 finding 1: a job_id with path-traversal segments must not let
    the fallback candidate path escape <worktree>/.synlynk/logs/."""
    import synlynk.jobs as jobs

    worktree = tmp_path / "wt"
    log_dir = worktree / ".synlynk" / "logs"
    log_dir.mkdir(parents=True)
    outside_dir = tmp_path / "outside"
    outside_dir.mkdir()
    (outside_dir / "secret.log").write_text("do not copy\n", encoding="utf-8")

    # Compute the traversal depth dynamically so the exploit actually reaches
    # outside_dir regardless of tmp_path's own nesting depth.
    rel = os.path.relpath(outside_dir, log_dir)
    traversal_job_id = f"{rel}/secret"

    result = jobs._preserve_job_log_before_worktree_removal(
        str(worktree), traversal_job_id, repo_root=str(tmp_path / "main"),
    )

    assert result is None
    assert not (tmp_path / "main" / ".synlynk" / "logs").exists()


def test_preserve_job_log_rejects_absolute_job_id(tmp_path):
    """gh:#6170 finding 1: an absolute job_id must not be joined verbatim --
    os.path.join silently discards the worktree prefix for an absolute second
    argument, which would otherwise let the candidate resolve to an arbitrary
    absolute path."""
    import synlynk.jobs as jobs

    worktree = tmp_path / "wt"
    (worktree / ".synlynk" / "logs").mkdir(parents=True)
    planted = tmp_path / "elsewhere" / "secret"
    planted.parent.mkdir(parents=True)
    (planted.parent / "secret.log").write_text("do not copy\n", encoding="utf-8")

    result = jobs._preserve_job_log_before_worktree_removal(
        str(worktree), str(planted), repo_root=str(tmp_path / "main"),
    )

    assert result is None
    assert not (tmp_path / "main" / ".synlynk" / "logs").exists()


def test_preserve_job_log_destination_stays_under_repo_root_logs_dir(tmp_path):
    """gh:#6170 finding 1: the durable destination path must also be
    validated to stay under <repo_root>/.synlynk/logs/ before copying."""
    import synlynk.jobs as jobs

    worktree = tmp_path / "wt"
    log_dir = worktree / ".synlynk" / "logs"
    log_dir.mkdir(parents=True)
    (log_dir / "job-y.log").write_text("raw\n", encoding="utf-8")

    result = jobs._preserve_job_log_before_worktree_removal(
        str(worktree), "job-y", repo_root=str(tmp_path / "main"),
    )

    assert result == str(tmp_path / "main" / ".synlynk" / "logs" / "job-y.log")
    assert os.path.isfile(result)


def test_preserve_job_log_rejects_symlinked_exit_sidecar(tmp_path):
    """gh:#6170 finding 2: a `.exit` sidecar that is a symlink must not be
    followed by `shutil.copy2` -- the sidecar copy must apply the same
    containment/symlink checks as the main log copy."""
    import synlynk.jobs as jobs

    worktree = tmp_path / "wt"
    log_dir = worktree / ".synlynk" / "logs"
    log_dir.mkdir(parents=True)
    (log_dir / "job-z.log").write_text("raw\n", encoding="utf-8")

    secret = tmp_path / "secret.txt"
    secret.write_text("do not copy\n", encoding="utf-8")
    (log_dir / "job-z.log.exit").symlink_to(secret)

    result = jobs._preserve_job_log_before_worktree_removal(
        str(worktree), "job-z", repo_root=str(tmp_path / "main"),
    )

    assert result == str(tmp_path / "main" / ".synlynk" / "logs" / "job-z.log")
    assert os.path.isfile(result)
    dest_exit = tmp_path / "main" / ".synlynk" / "logs" / "job-z.log.exit"
    assert not dest_exit.exists()


def test_preserve_job_log_sidecar_copy_failure_keeps_durable_pointer(tmp_path, monkeypatch):
    """gh:#6170 review: a failing optional `.exit` sidecar copy must not hide
    the durable pointer for an already-copied primary log."""
    import shutil

    import synlynk.jobs as jobs

    worktree = tmp_path / "wt"
    log_dir = worktree / ".synlynk" / "logs"
    log_dir.mkdir(parents=True)
    (log_dir / "job-s.log").write_text("raw\n", encoding="utf-8")
    (log_dir / "job-s.log.exit").write_text("0\n", encoding="utf-8")

    real_copy2 = shutil.copy2

    def flaky_copy2(src, dst, *args, **kwargs):
        if str(src).endswith(".exit"):
            raise OSError("sidecar copy failed")
        return real_copy2(src, dst, *args, **kwargs)

    monkeypatch.setattr(shutil, "copy2", flaky_copy2)
    job = {"id": "job-s"}

    result = jobs._preserve_job_log_before_worktree_removal(
        str(worktree), "job-s", job, repo_root=str(tmp_path / "main"),
    )

    expected = str(tmp_path / "main" / ".synlynk" / "logs" / "job-s.log")
    assert result == expected
    assert job["log_file_durable"] == expected
    assert os.path.isfile(expected)
    assert not os.path.exists(expected + ".exit")


def test_noop_cleanup_keeps_dirty_worktree(git_worktree_repo):
    import synlynk.jobs as jobs

    repo = git_worktree_repo
    path = _job_worktree(repo)
    (path / "untracked.txt").write_text("keep me")
    job = {"id": "job-dirty", "worktree_path": str(path), "worktree_branch": "dispatch/codex/noop"}

    assert jobs._cleanup_noop_worktree(job) is False
    assert path.exists()
    assert _git(repo, "show-ref", "--verify", "refs/heads/dispatch/codex/noop").returncode == 0


def test_capability_sweep_cleanup_removes_dirty_worktree(git_worktree_repo):
    import synlynk.jobs as jobs

    repo = git_worktree_repo
    path = _job_worktree(repo)
    (path / "calibration-output.txt").write_text("temporary calibration output")
    job = {
        "id": "job-calibration",
        "worktree_path": str(path),
        "worktree_branch": "dispatch/codex/noop",
        "task_type": "calibration",
        "base_sha": _git(path, "rev-parse", "HEAD").stdout.strip(),
    }

    assert jobs._cleanup_noop_worktree(job) is True
    assert not path.exists()
    assert subprocess.run(
        ["git", "-C", str(repo), "show-ref", "--verify", "refs/heads/dispatch/codex/noop"],
        capture_output=True,
    ).returncode == 0


def test_noop_cleanup_keeps_branch_with_diff_from_origin_main(git_worktree_repo):
    import synlynk.jobs as jobs

    repo = git_worktree_repo
    path = _job_worktree(repo)
    base = _git(path, "rev-parse", "HEAD").stdout.strip()
    (path / "change.txt").write_text("committed change")
    _git(path, "add", "change.txt")
    _git(path, "commit", "-m", "change")
    job = {"id": "job-diff", "base_sha": base, "worktree_path": str(path), "worktree_branch": "dispatch/codex/noop"}

    assert jobs._cleanup_noop_worktree(job) is False
    assert path.exists()
    assert _git(repo, "show-ref", "--verify", "refs/heads/dispatch/codex/noop").returncode == 0


def test_review_worktree_at_recorded_pr_base_is_removed(git_worktree_repo):
    from synlynk.jobs import _cleanup_noop_worktree

    path = _job_worktree(git_worktree_repo)
    (path / "pr.txt").write_text("PR change")
    _git(path, "add", "pr.txt")
    _git(path, "commit", "-m", "PR change")
    base = _git(path, "rev-parse", "HEAD").stdout.strip()

    assert _cleanup_noop_worktree({"worktree_path": str(path), "base_sha": base})
    assert not path.exists()
    _git(git_worktree_repo, "show-ref", "--verify", "refs/heads/dispatch/codex/noop")


def test_main_equivalent_worktree_without_recorded_base_is_kept(git_worktree_repo):
    from synlynk.jobs import _cleanup_noop_worktree

    path = _job_worktree(git_worktree_repo)
    assert not _cleanup_noop_worktree({"worktree_path": str(path)})
    assert path.exists()


def test_main_equivalent_worktree_with_non_main_recorded_base_is_kept(git_worktree_repo):
    from synlynk.jobs import _cleanup_noop_worktree

    path = _job_worktree(git_worktree_repo)
    _git(path, "commit", "--allow-empty", "-m", "PR base outside main")
    base = _git(path, "rev-parse", "HEAD").stdout.strip()
    _git(path, "commit", "--allow-empty", "-m", "PR follow-up")
    assert not _cleanup_noop_worktree({"worktree_path": str(path), "base_sha": base})
    assert path.exists()


def test_noop_cleanup_keeps_worktree_after_branch_switch(git_worktree_repo):
    from synlynk.jobs import _cleanup_noop_worktree

    path = _job_worktree(git_worktree_repo)
    base = _git(path, "rev-parse", "HEAD").stdout.strip()
    _git(path, "checkout", "-b", "different-branch")
    job = {"worktree_path": str(path), "worktree_branch": "dispatch/codex/noop", "base_sha": base}

    assert not _cleanup_noop_worktree(job)
    assert path.exists()
    assert job["worktree_branch"] == "dispatch/codex/noop"
