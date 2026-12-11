"""Database-neutral calibration task definitions and seeding."""

import uuid
from datetime import datetime, timezone


_ROLE_TASK_TEMPLATES = {
    "pm": {
        "basic": "Write a 3-bullet status update summarizing a completed feature.",
        "intermediate": "Triage this bug report into a GitHub issue with severity and repro steps: {context}",
        "advanced": "Draft a roadmap section reconciling two conflicting stakeholder priorities: {context}",
    },
    "architect": {
        "basic": "List the trade-offs between two database indexing strategies for {context}.",
        "intermediate": "Design a data model for {context} with at least 2 tables and their relationships.",
        "advanced": "Review this system design for a race condition and propose a fix: {context}",
    },
    "tpm": {
        "basic": "Break a 3-step feature into a dependency-ordered task list.",
        "intermediate": "Identify the critical path across 4 parallel workstreams: {context}",
        "advanced": "Reconcile a slipping deadline against two blocked dependencies: {context}",
    },
    "dev": {
        "basic": "Write a minimal Python function demonstrating {context}.",
        "intermediate": "Fix a failing test given this stack trace: {context}",
        "advanced": "Refactor this function to remove duplication while preserving behavior: {context}",
    },
    "designer": {
        "basic": "Describe a simple 3-field form layout for {context}.",
        "intermediate": "Propose a navigation structure for a 5-page app: {context}",
        "advanced": "Resolve a usability conflict between mobile and desktop layouts: {context}",
    },
    "qa": {
        "basic": "Write 3 test cases for {context}.",
        "intermediate": "Identify an edge case this test suite misses: {context}",
        "advanced": "Design a regression test strategy for a flaky integration test: {context}",
    },
    "marketing": {
        "basic": "Write a 1-sentence pitch for {context}.",
        "intermediate": "Draft a changelog entry for a breaking change: {context}",
        "advanced": "Reconcile messaging across two conflicting positioning statements: {context}",
    },
    "synlynk-bot": {
        "basic": "Summarize a devlog entry in 2 sentences.",
        "intermediate": "Detect drift between two versions of a roadmap doc: {context}",
        "advanced": "Reconcile a merge conflict in a union-merged markdown file: {context}",
    },
}


def seed_calibration_tasks(conn) -> None:
    """Idempotently seed the role/difficulty calibration task pool."""
    existing = {
        (row[0], row[1])
        for row in conn.execute("SELECT role, difficulty FROM capability_calibration_tasks").fetchall()
    }
    now = datetime.now(timezone.utc).isoformat()
    for role, by_difficulty in _ROLE_TASK_TEMPLATES.items():
        for difficulty, template in by_difficulty.items():
            if (role, difficulty) in existing:
                continue
            conn.execute(
                "INSERT INTO capability_calibration_tasks "
                "(task_id, role, skill, difficulty, prompt_template, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (str(uuid.uuid4()), role, "general", difficulty, template, now),
            )
    conn.commit()
