import os
import subprocess

TRAILERS = {"claude": "Co-Authored-By: Claude", "codex": "Co-Authored-By: Codex",
            "agy": "Co-Authored-By: Agy", "grok": "Co-Authored-By: Grok",
            "muse": "Co-Authored-By: Muse Spark"}


def _run(tmp_path, harness, body):
    msg = tmp_path / "msg"
    msg.write_text(body)
    env = {**os.environ}
    if harness:
        env["SYNLYNK_HARNESS_NAME"] = harness
    else:
        env.pop("SYNLYNK_HARNESS_NAME", None)
    return subprocess.run(["sh", "githooks/commit-msg", str(msg)], env=env, capture_output=True, text=True)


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
    hook = os.path.abspath("githooks/commit-msg")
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
