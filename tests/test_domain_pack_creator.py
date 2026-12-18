import pytest

from synlynk.domain_pack_creator import BuildError, BuildRequest, digest, stage, validate
from test_domain_pack_content import _sample_v4_pack


def test_v4_cannot_validate_without_release_inputs(tmp_path):
    pack = _sample_v4_pack()
    request = BuildRequest(pack, [{"id": f"{pack['industry']}/{pack['domain']}",
                                  "version": pack["version"], "sha256": digest(pack)}])
    revision = stage(tmp_path, request, "draft")
    with pytest.raises(BuildError, match="release inputs"):
        validate(tmp_path, revision)


def test_v4_validation_runs_release_gate_and_rechecks_metrics(tmp_path):
    import hashlib
    import json

    from dataclasses import replace

    from synlynk.domain_pack_content import SpendLedger, freeze_gold_key, propose_gold_key
    from synlynk.domain_pack_creator import ReleaseInputs, draft_v4, read_validation
    from test_domain_pack_eval import _FakeHarness, _frozen_gold_key, _sample_v4_pack

    pack = _sample_v4_pack()
    passage = b"Cited passage"
    pack["graph"]["nodes"]["s12"]["content_hash"] = "sha256:" + hashlib.sha256(passage).hexdigest()
    original = _frozen_gold_key()
    items = [replace(item, critical_nodes=[*item.critical_nodes, "mobile:t-room"])
             for item in original.items]
    key = freeze_gold_key(propose_gold_key(original.pack_id, original.pack_version, items))
    request = draft_v4([passage], extractor=lambda sources: pack, gold_key=key)
    revision = stage(tmp_path, request, "draft")
    harness = _FakeHarness()
    release = ReleaseInputs(
        gold_key=key, fetch=lambda source: passage,
        supports=lambda claim, source, observed: observed == passage,
        command_runner=lambda command: (0, "", ""),
        runner=harness.run, grader=harness.grade, model=harness.model,
        executor_harness="codex", grader_harness="claude", ledger=SpendLedger(),
    )

    record = validate(tmp_path, revision, release=release)
    assert record["release"]["gold_key_sha256"] == key.sha256
    assert read_validation(tmp_path, revision, request)["record"] == record
    assert all(r.context for r in harness.requests if r.arm == "with_pack")
    assert all(not r.context for r in harness.requests if r.arm == "without_pack")

    path = tmp_path / ".synlynk" / "domain_packs" / "validation" / f"{revision}.json"
    value = json.loads(path.read_bytes())
    value["record"]["release"]["metrics"]["ab"]["harmful_answers"] = 2
    path.write_text(json.dumps(value))
    with pytest.raises(BuildError, match="release gate failed"):
        read_validation(tmp_path, revision, request)
