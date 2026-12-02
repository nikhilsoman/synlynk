"""Guard the swarm monetization design contract against silent section loss."""

from pathlib import Path


SPEC_PATH = (
    Path(__file__).resolve().parents[1]
    / "docs"
    / "superpowers"
    / "specs"
    / "2026-12-03-swarm-infrastructure-monetization-wallets-metering-stripe-design.md"
)

REQUIRED_HEADINGS = (
    "## 1. Intent",
    "## 2. Goals, non-goals, and anti-goals",
    "## 4. Ownership and source-of-truth boundaries",
    "## 5. Domain model",
    "## 6. Quote, reserve, meter, settle",
    "## 7. Spend controls and active-run exhaustion",
    "## 8. Stripe rails",
    "## 9. Reconciliation and FinOps alignment",
    "## 13. Verification and acceptance criteria",
    "## 14. Launch gates and open external decisions",
)

REQUIRED_PHRASES = (
    "does not authorize implementation",
    "double-entry",
    "integer micro-US-dollars",
    "cost_entries_effective",
    "milestone_lease_completed",
    "Stripe webhook",
    "idempotency",
    "provider-confirmed destruction",
    "90% target gross margin",
    "85% publishing floor",
    "At 95%",
    "at 100%",
    "promo_workspace_limit",
    "durable outbox",
    "at least every 15 seconds",
    "refund_pending",
    "Re-parenting is blocked",
)


def test_swarm_monetization_spec_exists():
    assert SPEC_PATH.is_file(), f"missing design spec at {SPEC_PATH}"


def test_swarm_monetization_spec_covers_locked_contract():
    text = SPEC_PATH.read_text(encoding="utf-8")
    missing_headings = [heading for heading in REQUIRED_HEADINGS if heading not in text]
    missing_phrases = [phrase for phrase in REQUIRED_PHRASES if phrase not in text]
    assert not missing_headings, f"spec missing headings: {missing_headings}"
    assert not missing_phrases, f"spec missing locked phrases: {missing_phrases}"
    assert "TBD" not in text
    assert "TODO" not in text
