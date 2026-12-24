import json
from pathlib import Path

import pytest

from synlynk.models import BUILTIN_MODEL_CATALOG, resolve_tier_model


@pytest.mark.parametrize("tier", ["fast", "pro", "reasoning"])
def test_agy_tier_resolves_to_gemini_on_fresh_db(tier, tmp_path, monkeypatch):
    monkeypatch.setattr("synlynk.models.discovered_model_ids", lambda _harness: [])
    assert resolve_tier_model(tier, "agy", repo_path=str(tmp_path)).startswith("gemini")


def test_builtin_agy_catalog_contains_only_gemini():
    assert [
        model.model_id
        for model in BUILTIN_MODEL_CATALOG
        if model.harness_binding == "agy" and not model.model_id.startswith("gemini")
    ] == []


def test_tracked_agy_catalog_contains_only_gemini():
    path = Path(__file__).resolve().parents[1] / ".synlynk" / "models.json"
    assert [
        row["model_id"]
        for row in json.loads(path.read_text())["models"]
        if row["harness"] == "agy" and not row["model_id"].startswith("gemini")
    ] == []
