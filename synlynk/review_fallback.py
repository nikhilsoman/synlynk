"""Verify the GitHub effect attributable to a review dispatch."""

from datetime import datetime, timezone

from synlynk.gh_verify import _gh_logins_match, _parse_iso8601


def review_posted_for_attempt(
    reviews, *, head_oid, expected_author, started_at, completed_at,
    next_attempt_started_at=None, now=None,
):
    start = _parse_iso8601(started_at, naive_as="local")
    if not head_oid or not expected_author or start is None:
        return "review_not_posted"

    completion = _parse_iso8601(completed_at, naive_as="local")
    next_start = _parse_iso8601(next_attempt_started_at, naive_as="local")
    end = completion or next_start or now or datetime.now(timezone.utc)
    for review in reviews or []:
        if (review.get("commit") or {}).get("oid") != head_oid:
            continue
        if not _gh_logins_match((review.get("author") or {}).get("login"), expected_author):
            continue
        submitted = _parse_iso8601(review.get("submittedAt"))
        if submitted is not None and start <= submitted <= end:
            if next_start is None or submitted < next_start:
                return "posted"
    return "review_not_posted"
