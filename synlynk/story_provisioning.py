"""Story provisioning helpers for dispatch story_id resolution."""

from contextlib import closing
from difflib import get_close_matches
import json
import os
import re
import subprocess
import sys
import time

from synlynk._lazy import pkg as _pkg

_ISSUE_NUMBER_RE = re.compile(r"#(\d+)")

_DISCIPLINE_KEYWORDS = {
    "frontend": ("frontend", "css", "html", "ui ", "react"),
    "backend": ("backend", "api", "server", "database", "db_path", "sqlite"),
    "data": ("data pipeline", "etl", "dataset"),
    "ml": ("model training", "ml ", "machine learning"),
    "testing": ("test", "pytest", "selftest", "flaky"),
    "security": ("security", "auth", "vulnerability", "cve"),
    "devops": ("ci ", "deploy", "pipeline", "docker", "infra"),
    "docs": ("docs", "documentation", "readme", "blog post"),
    "architecture": ("architecture", "redesign", "refactor"),
}

_ORG_DOMAIN_LABEL_MAP = {
    "documentation": "content",
}


def _detect_issue_number(task_text: str, issue=None):
    """Resolve an issue number from an explicit flag or task text."""
    if issue is not None:
        return int(issue)
    match = _ISSUE_NUMBER_RE.search(task_text or "")
    if match:
        return int(match.group(1))
    return None


def _classify_heuristic(issue_number, task_text: str) -> dict:
    """Classify a story using GitHub issue metadata or task text keywords."""
    title = None
    haystack = (task_text or "").lower()
    labels = []

    if issue_number is not None:
        try:
            result = subprocess.run(
                ["gh", "issue", "view", str(issue_number), "--json", "title,body,labels"],
                capture_output=True,
                text=True,
                timeout=10,
            )
            if result.returncode == 0:
                issue_data = json.loads(result.stdout)
                title = issue_data.get("title")
                labels = [str(lbl.get("name", "")).lower() for lbl in issue_data.get("labels", [])]
                haystack = f"{title or ''} {issue_data.get('body') or ''} {task_text or ''}".lower()
        except (FileNotFoundError, subprocess.SubprocessError, json.JSONDecodeError, OSError):
            pass

    if title is None:
        title = (task_text or "").strip()[:200] or f"Ad-hoc dispatch {int(time.time())}"

    discipline = None
    for candidate, keywords in _DISCIPLINE_KEYWORDS.items():
        if any(kw in haystack for kw in keywords) or candidate in labels:
            discipline = candidate
            break

    if discipline is None and "bug" in labels:
        discipline = "backend"

    org_domain = None
    for label in labels:
        if label in _ORG_DOMAIN_LABEL_MAP:
            org_domain = _ORG_DOMAIN_LABEL_MAP[label]
            break

    return {
        "title": title,
        "discipline": discipline,
        "org_domain": org_domain,
        "role": None,
        "stage": None,
    }


def classify_story(issue_number, task_text: str, method: str = "heuristic") -> dict:
    """Dispatch to the configured story classification method."""
    if method == "heuristic":
        return _classify_heuristic(issue_number, task_text)
    if method == "llm":
        raise NotImplementedError("story classification method 'llm' is not yet implemented")
    if method == "pm_manual":
        raise NotImplementedError("story classification method 'pm_manual' is not yet implemented")
    raise ValueError(f"Unknown story_classification method: {method!r}")


def validate_explicit_story_id(story_id: str, db_conn=None) -> bool:
    """Accept a known story or issue alias, and fail closed otherwise."""
    from synlynk.board import _open_product_db

    def lookup(conn):
        ids = {row[0] for row in conn.execute("SELECT story_id FROM stories")}
        if story_id in ids:
            return True, ids
        alias = re.fullmatch(r"gh:#(\d+)", story_id)
        if not alias:
            return False, ids
        number = str(int(alias[1]))
        if f"story-issue-{number}" in ids:
            return True, ids
        columns = {row[1] for row in conn.execute("PRAGMA table_info(stories)")}
        reference_columns = [column for column in ("gh_issue", "source_ref") if column in columns]
        if not reference_columns:
            return False, ids
        references = (number, f"#{number}", f"gh:#{number}")
        url = f"https://github.com/%/issues/{number}"
        conditions = " OR ".join(
            f"({column} IN (?, ?, ?) OR {column} LIKE ?)" for column in reference_columns
        )
        match = conn.execute(
            f"SELECT 1 FROM stories WHERE {conditions} LIMIT 1",
            (*references, url) * len(reference_columns),
        ).fetchone()
        return bool(match), ids

    central_ids = local_ids = set()
    try:
        central, _ = _open_product_db(read_only=True)
        with closing(central):
            found, central_ids = lookup(central)
            if found:
                return True
    except Exception as exc:
        print(f"warning: central story lookup failed for {story_id!r}: {exc}", file=sys.stderr)

    try:
        if db_conn is None:
            with closing(_pkg("_get_db")()) as local:
                found, local_ids = lookup(local)
        else:
            found, local_ids = lookup(db_conn)
        if found:
            return True
    except Exception as exc:
        print(f"warning: local story lookup failed for {story_id!r}: {exc}", file=sys.stderr)

    matches = get_close_matches(story_id, sorted(central_ids | local_ids), n=3, cutoff=0)
    suggestions = f" Nearest story IDs: {', '.join(matches)}." if matches else ""
    raise ValueError(
        f"Unknown story ID {story_id!r}.{suggestions} Use --create-story to create it."
    )


def resolve_or_create_story_id(task_text: str, issue=None, timestamp: float = None,
                               story_id: str = None, *, create_story: bool = False) -> str:
    """Return an existing or newly-created story_id for a dispatch."""
    if story_id and not create_story:
        validate_explicit_story_id(story_id)
        return story_id
    issue_number = None if story_id else _detect_issue_number(task_text, issue=issue)
    if not story_id:
        if issue_number is not None:
            story_id = f"story-issue-{issue_number}"
        else:
            story_id = f"story-adhoc-{int(timestamp if timestamp is not None else time.time())}"

    get_db = _pkg("_get_db")
    if get_db is None:
        return story_id
    conn = get_db()
    if conn is None:
        return story_id
    try:
        exists = conn.execute(
            "SELECT 1 FROM stories WHERE story_id=?",
            (story_id,),
        ).fetchone()
    except Exception:
        return story_id
    if exists:
        return story_id

    load_config = _pkg("load_config")
    config = load_config() if load_config else {}
    method = (config.get("story_classification") or {}).get("method", "heuristic")
    classification = classify_story(issue_number, task_text, method=method)
    normalize_tags = _pkg("_normalize_capability_tags")
    engg_domain = classification["discipline"] or "backend"
    org_domain = classification["org_domain"] or "platform"
    role = classification["role"] or "dev"
    stage = classification["stage"] or "open"
    if normalize_tags:
        engg_domain, org_domain, role, stage = normalize_tags(
            engg_domain,
            org_domain,
            discipline=classification["discipline"],
            role=classification["role"],
            stage=classification["stage"],
        )[0:4]
        if classification["discipline"] is None:
            engg_domain = engg_domain or "backend"
    tags_json = json.dumps([])
    stack_tags_json = json.dumps([])
    industry = config.get("industry", "unknown")
    conn = get_db()
    if conn is None:
        return story_id
    try:
        conn.execute(
            "INSERT INTO stories (story_id, title, engg_domain, discipline, org_domain, role, stage, "
            "org_domain_tags, stack_tags, industry, phase) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                story_id,
                classification["title"],
                engg_domain,
                classification["discipline"] or engg_domain,
                org_domain,
                role,
                stage,
                tags_json,
                stack_tags_json,
                industry,
                "build",
            ),
        )
        from synlynk.governs_engine import associate_story
        associate_story(
            conn,
            story_id,
            title=classification["title"],
            issue_number=issue_number,
            text_content=task_text,
            emit=False,
        )
        conn.commit()
    except Exception:
        return story_id
    return story_id


def cmd_backfill_capability_ratings() -> tuple:
    """Backfill capability ratings for jobs missing story_id."""
    load_jobs = _pkg("_load_jobs")
    save_jobs = _pkg("_save_jobs")
    write_rating = _pkg("_write_capability_rating")

    jobs = load_jobs() if load_jobs else []
    backfilled = 0
    skipped = 0

    for job in jobs:
        if job.get("story_id"):
            continue

        log_file = job.get("log_file")
        if not log_file or not os.path.exists(log_file):
            skipped += 1
            continue

        try:
            with open(log_file) as f:
                log_text = f.read()
        except OSError:
            skipped += 1
            continue

        try:
            story_id = resolve_or_create_story_id(job.get("task", ""))
        except Exception:
            skipped += 1
            continue

        original_story_id = job.get("story_id", "")
        job["story_id"] = story_id
        try:
            if write_rating is None:
                raise RuntimeError("synlynk._write_capability_rating is unavailable")
            write_rating(job, log_text)
        except ValueError:
            job["story_id"] = original_story_id
            skipped += 1
            continue
        backfilled += 1

    if save_jobs:
        save_jobs(jobs)
    print(f"  ✓ backfilled {backfilled}, skipped {skipped}")
    return backfilled, skipped
