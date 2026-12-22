from pathlib import Path


DESIGN = Path("docs/superpowers/specs/2026-12-03-superagents-pipeline-design.md")


def test_superagents_design_documents_the_three_phase_pipeline_and_scope_boundary():
    text = DESIGN.read_text(encoding="utf-8")

    assert "Corpus Collection" in text
    assert "Post-training / Distillation" in text
    assert "synlynk Inference" in text
    assert "standalone project" in text
    assert "outside the dev-preview GOVERNS tree" in text
