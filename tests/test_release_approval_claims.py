import json
from concurrent.futures import ThreadPoolExecutor
from subprocess import CompletedProcess
from threading import Barrier, Lock

import pytest

from synlynk.release_approval import Candidate, short_digest
from synlynk.release_approval_github import ClaimExists, create_claim, create_done, read_claim


REPO = "owner/repo"
CANDIDATE = Candidate("1.2.3", "a" * 40, "b" * 64)
DIGEST = short_digest(CANDIDATE)
REF = f"refs/release-claims/v1.2.3-{DIGEST}"


class FakeGitHub:
    def __init__(self):
        self.refs = {}
        self.lock = Lock()
        self.calls = []

    def __call__(self, args):
        with self.lock:
            self.calls.append(args)
            if args[:4] == ["api", "--method", "POST", f"repos/{REPO}/git/refs"]:
                _, _, _, _, ref_flag, ref_field, sha_flag, sha_field = args
                assert ref_flag == sha_flag == "-f"
                ref = ref_field.removeprefix("ref=")
                sha = sha_field.removeprefix("sha=")
                if ref in self.refs:
                    return CompletedProcess(args, 1, '{"message":"Reference already exists"}',
                                            "gh: Reference already exists (HTTP 422)\n")
                self.refs[ref] = sha
            else:
                assert len(args) == 2
                assert args[0] == "api"
                assert args[1].startswith(f"repos/{REPO}/git/ref/")
                ref = "refs/" + args[1].split("/git/ref/", 1)[1]
                if ref not in self.refs:
                    return CompletedProcess(args, 1, "", "gh: Not Found (HTTP 404)\n")
            return CompletedProcess(args, 0, json.dumps({
                "ref": ref, "object": {"sha": self.refs[ref], "type": "commit"}
            }), "")


def test_concurrent_claim_has_one_winner():
    github = FakeGitHub()
    start = Barrier(2)

    def claim(attempt):
        start.wait(timeout=5)
        return create_claim(github, REPO, CANDIDATE, 123, attempt)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(claim, ["first", "second"]))

    assert results.count(None) == 1
    assert results.count(ClaimExists) == 1
    assert github.refs == {REF: CANDIDATE.commit_sha}
    assert all(call[1:3] == ["--method", "POST"] for call in github.calls)


def test_existing_claim_can_be_read_for_same_candidate_resume():
    github = FakeGitHub()
    assert create_claim(github, REPO, CANDIDATE, 123, "initial") is None
    assert create_claim(github, REPO, CANDIDATE, 123, "retry") is ClaimExists
    assert read_claim(github, REPO, CANDIDATE.version, DIGEST) == (
        {"sha": CANDIDATE.commit_sha, "digest": DIGEST}, False
    )


def test_done_ref_is_idempotent():
    github = FakeGitHub()
    create_claim(github, REPO, CANDIDATE, 123, "initial")
    assert create_done(github, REPO, CANDIDATE) is None
    assert create_done(github, REPO, CANDIDATE) is None
    assert github.refs == {REF: CANDIDATE.commit_sha, f"{REF}-done": CANDIDATE.commit_sha}
    assert read_claim(github, REPO, CANDIDATE.version, DIGEST)[1] is True


def test_done_ref_conflict_fails_closed():
    github = FakeGitHub()
    create_claim(github, REPO, CANDIDATE, 123, "initial")
    github.refs[f"{REF}-done"] = "c" * 40
    with pytest.raises(RuntimeError):
        create_done(github, REPO, CANDIDATE)
    assert github.refs[f"{REF}-done"] == "c" * 40


@pytest.mark.parametrize("stderr", [
    "gh: Validation Failed (HTTP 422)",
    "gh: Reference already exists (HTTP 403)",
    "network error",
])
def test_other_creation_errors_fail_closed(stderr):
    def runner(args):
        return CompletedProcess(args, 1, "", stderr)

    with pytest.raises(RuntimeError):
        create_claim(runner, REPO, CANDIDATE, 123, "initial")
