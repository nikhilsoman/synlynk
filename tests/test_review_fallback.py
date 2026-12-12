from datetime import datetime, timezone

import pytest

from synlynk import review_fallback as rf


T0 = "2026-12-12T10:00:00Z"
T1 = "2026-12-12T10:05:00Z"
AUTHOR = "synlynk-synlynk-qa"
REVIEW = {
    "author": {"login": AUTHOR},
    "state": "APPROVED",
    "submittedAt": "2026-12-12T10:03:00Z",
    "commit": {"oid": "abc"},
}


@pytest.mark.parametrize(
    ("review", "overrides", "expected"),
    [
        (REVIEW, {}, "posted"),
        (REVIEW, {"head_oid": "old"}, "review_not_posted"),
        (REVIEW, {"head_oid": None}, "review_not_posted"),
        (REVIEW, {"started_at": "bad"}, "review_not_posted"),
        (REVIEW, {"expected_author": "other"}, "review_not_posted"),
        (dict(REVIEW, submittedAt="2026-12-12T11:00:00Z"), {}, "review_not_posted"),
        (REVIEW, {"completed_at": None, "next_attempt_started_at": T1}, "posted"),
        (REVIEW, {"next_attempt_started_at": REVIEW["submittedAt"]}, "review_not_posted"),
        (
            dict(REVIEW, submittedAt="2026-12-12T10:30:00Z"),
            {"completed_at": None, "next_attempt_started_at": T1},
            "review_not_posted",
        ),
        (
            dict(REVIEW, submittedAt="2026-12-12T10:30:00Z"),
            {
                "completed_at": None,
                "next_attempt_started_at": "bad",
                "now": datetime(2026, 12, 12, 10, 5, tzinfo=timezone.utc),
            },
            "review_not_posted",
        ),
    ],
)
def test_review_posted_for_attempt(review, overrides, expected):
    attempt = dict(head_oid="abc", expected_author=AUTHOR, started_at=T0, completed_at=T1)
    assert rf.review_posted_for_attempt([review], **(attempt | overrides)) == expected
