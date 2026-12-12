import os
import pathlib
import subprocess

TRAILERS = {"claude": "Co-Authored-By: Claude", "codex": "Co-Authored-By: Codex",
            "agy": "Co-Authored-By: Agy", "grok": "Co-Authored-By: Grok",
            "muse": "Co-Authored-By: Muse Spark"}


HOOK = pathlib.Path(__file__).resolve().parent.parent / "githooks" / "commit-msg"


def _run(tmp_path, harness, body, branch=None, detach=False):
    """Run the hook inside a throwaway repo on an explicit branch.

    The hook reads the current branch, so running it from the suite's own
    checkout made results depend on whichever branch the tests ran from.
    """
    repo = tmp_path / "repo"
    if branch is None:
        branch = "feat/%s/t" % harness if harness in TRAILERS else "scratch"
    subprocess.run(["git", "init", "-q", "-b", branch, str(repo)], check=True)
    if detach:
        subprocess.run(
            ["git", "-c", "user.name=t", "-c", "user.email=t@example.com",
             "commit", "-q", "--allow-empty", "-m", "x"], cwd=repo, check=True)
        subprocess.run(["git", "checkout", "-q", "--detach"], cwd=repo, check=True)
    msg = tmp_path / "msg"
    msg.write_text(body)
    env = {**os.environ}
    if harness:
        env["SYNLYNK_HARNESS_NAME"] = harness
    else:
        env.pop("SYNLYNK_HARNESS_NAME", None)
    return subprocess.run(["sh", str(HOOK), str(msg)], cwd=repo, env=env, capture_output=True, text=True)


def test_muse_commit_with_codex_trailer_is_rejected(tmp_path):
    r = _run(tmp_path, "muse", "feat: x\n\nCo-Authored-By: Codex <noreply@openai.com>\n")
    assert r.returncode != 0 and "trailer" in r.stderr.lower()


def test_muse_commit_with_muse_trailer_passes(tmp_path):
    assert _run(tmp_path, "muse", "feat: x\n\nCo-Authored-By: Muse Spark <noreply@meta.com>\n").returncode == 0


def test_missing_harness_name_does_not_block_human_commits(tmp_path):
    assert _run(tmp_path, None, "feat: x\n").returncode == 0


def test_wrong_harness_name_is_rejected(tmp_path):
    r = _run(tmp_path, "nonsense", "feat: x\n\nCo-Authored-By: Codex <noreply@openai.com>\n")
    assert r.returncode != 0


def _run_on_branch(tmp_path, branch, harness):
    hook = str(HOOK)
    subprocess.run(["git", "init", "-q", "-b", branch, str(tmp_path)], check=True)
    msg = tmp_path / "msg"
    msg.write_text("feat: x\n\n" + TRAILERS[harness] + " <noreply@example.com>\n")
    env = {**os.environ, "SYNLYNK_HARNESS_NAME": harness}
    return subprocess.run(["sh", hook, str(msg)], cwd=tmp_path, env=env, capture_output=True, text=True)


def test_muse_commit_on_another_harness_branch_is_rejected(tmp_path):
    r = _run_on_branch(tmp_path, "feat/codex/x", "muse")
    assert r.returncode != 0 and "namespace" in r.stderr


def test_muse_commit_on_muse_or_neutral_branch_passes(tmp_path):
    assert _run_on_branch(tmp_path / "a", "feat/muse/x", "muse").returncode == 0
    assert _run_on_branch(tmp_path / "b", "docs/anything", "muse").returncode == 0


def test_trailer_must_end_at_a_word_boundary(tmp_path):
    r = _run(tmp_path, "muse", "feat: x\n\nCo-Authored-By: Muse SparkX <noreply@meta.com>\n")
    assert r.returncode != 0 and "missing required trailer" in r.stderr


def test_trailer_with_longer_model_suffix_still_passes(tmp_path):
    # Real trailers carry a model name after the harness name.
    assert _run(tmp_path, "claude", "feat: x\n\nCo-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>\n").returncode == 0


def test_muse_trailer_passes_regardless_of_the_suite_checkout_branch(tmp_path):
    # Regression: this used to depend on the branch the tests ran from.
    body = "feat: x\n\nCo-Authored-By: Muse Spark <noreply@meta.com>\n"
    assert _run(tmp_path / "a", "muse", body, branch="dispatch/muse/job-1").returncode == 0
    assert _run(tmp_path / "b", "muse", body, branch="main").returncode == 0


def test_detached_head_skips_the_branch_check_but_not_the_trailer_check(tmp_path):
    ok = "feat: x\n\nCo-Authored-By: Muse Spark <noreply@meta.com>\n"
    bad = "feat: x\n\nCo-Authored-By: Codex <noreply@openai.com>\n"
    assert _run(tmp_path / "a", "muse", ok, detach=True).returncode == 0
    assert _run(tmp_path / "b", "muse", bad, detach=True).returncode != 0


# ---- #5832 re-review: only the final trailer paragraph counts ----------------------

def test_trailer_in_the_subject_line_is_not_a_trailer(tmp_path):
    r = _run(tmp_path, "muse", "Co-Authored-By: Muse Spark <noreply@meta.com>\n")
    assert r.returncode != 0 and "missing required trailer" in r.stderr


def test_trailer_in_the_subject_with_a_body_but_no_trailer_is_rejected(tmp_path):
    body = "Co-Authored-By: Muse Spark <noreply@meta.com>\n\nsome body text\n"
    assert _run(tmp_path, "muse", body).returncode != 0


def test_trailer_in_a_middle_paragraph_is_rejected(tmp_path):
    body = "feat: x\n\nCo-Authored-By: Muse Spark <noreply@meta.com>\n\nfinal paragraph\n"
    assert _run(tmp_path, "muse", body).returncode != 0


def test_trailer_in_the_final_paragraph_passes_with_other_trailers(tmp_path):
    body = ("feat: x\n\nbody\n\nSigned-off-by: T <t@example.com>\n"
            "Co-Authored-By: Muse Spark <noreply@meta.com>\n")
    assert _run(tmp_path, "muse", body).returncode == 0


def test_comment_lines_and_trailing_blank_lines_are_ignored(tmp_path):
    body = ("feat: x\n\nCo-Authored-By: Muse Spark <noreply@meta.com>\n\n"
            "# Please enter the commit message\n# Co-Authored-By: Codex <x>\n\n")
    assert _run(tmp_path, "muse", body).returncode == 0


def test_another_harness_trailer_in_the_final_paragraph_is_still_rejected(tmp_path):
    body = ("feat: x\n\nCo-Authored-By: Muse Spark <noreply@meta.com>\n"
            "Co-Authored-By: Codex <noreply@openai.com>\n")
    assert _run(tmp_path, "muse", body).returncode != 0


def test_transport_harnesses_are_not_unknown(tmp_path):
    for name in ("local", "openrouter"):
        r = _run(tmp_path / name, name, "feat: x\n\nbody\n", branch="feat/%s/t" % name)
        assert r.returncode == 0, (name, r.stderr)


def test_transport_harness_still_cannot_use_another_harness_trailer(tmp_path):
    r = _run(tmp_path, "local", "feat: x\n\nCo-Authored-By: Codex <noreply@openai.com>\n")
    assert r.returncode != 0 and "another harness" in r.stderr
