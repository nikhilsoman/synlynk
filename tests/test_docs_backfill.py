from synlynk.docs_backfill import cmd_docs_backfill


def test_status_lines_with_trailing_context(tmp_path, capsys):
    directory = tmp_path / 'docs/strategy'
    directory.mkdir(parents=True)
    for name, body in {
        'approved.md': 'Status: approved (x, date) - unblocks gh:#2170',
        'plan.md': 'Status: Plan only - implement after #832',
        'unknown.md': 'Status: unknown - see #2170',
        'prefix.md': 'Status: approvedly #2170',
    }.items():
        (directory / name).write_text(body)
    cmd_docs_backfill(tmp_path)
    rows = {line.split('\t')[0].split('/')[-1]: line.split('\t') for line in capsys.readouterr().out.splitlines() if '\t' in line}
    assert (rows['approved.md'][1], rows['approved.md'][3]) == ('approved', 'high')
    assert rows['plan.md'][1] == 'proposed'
    assert (rows['unknown.md'][1], rows['unknown.md'][3]) == ('none', 'low')
    assert rows['prefix.md'][1] == 'none'


def test_dry_run_reports_evidence_and_leaves_files_unchanged(tmp_path, capsys):
    directory = tmp_path / "docs/strategy"
    directory.mkdir(parents=True)
    bodies = {
        "old.md": "PR #1234 merged.\n",
        "new.md": "**Supersedes:** `old.md`\nShipped in v1.2.3.\n",
        "merged.md": "PR #4321 merged.\n",
        "draft.md": "See #4321 for the proposed work.\n",
        "pending.md": "PR #1234 has not merged.\n",
    }
    for name, body in bodies.items():
        (directory / name).write_text(body)

    assert cmd_docs_backfill(tmp_path, apply=False) == 0
    report = capsys.readouterr().out
    for name, status, reason, confidence in (
        ("old.md", "superseded", "new.md", "high"),
        ("new.md", "implemented", "v1.2.3", "medium"),
        ("merged.md", "none", "No clear evidence", "low"),
        ("draft.md", "none", "No clear evidence", "low"),
        ("pending.md", "none", "No clear evidence", "low"),
    ):
        row = next(line for line in report.splitlines() if f"docs/strategy/{name}" in line)
        assert all(value in row for value in (status, reason, confidence))
    assert {name: (directory / name).read_text() for name in bodies} == bodies


def test_apply_preserves_body_bytes_and_existing_headers(tmp_path):
    bodies = {
        "docs/strategy/old.md": b"\xef\xbb\xbf# Old\r\nOriginal body",
        "docs/superpowers/plans/new.md": (
            b"---\nstatus: implemented\nsupersedes:\n  - docs/strategy/old.md\n---\n"
        ),
        "docs/strategy/empty-header.md": b"---\n---\nPR #1234 merged.\n",
        "docs/strategy/broken-header.md": b"---\nPR #1234 merged.\n",
        "docs/strategy/no-status.md": b"---\ntitle: Existing\n---\nPR #1234 merged.\n",
        "docs/blog/post.md": b"PR #1234 merged.\n",
    }
    for name, body in bodies.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(body)

    assert cmd_docs_backfill(tmp_path, apply=True) == 0
    bodies["docs/strategy/old.md"] = (
        b"\xef\xbb\xbf---\r\nstatus: superseded\r\n---\r\n\r\n# Old\r\nOriginal body"
    )
    assert cmd_docs_backfill(tmp_path, apply=True) == 0
    assert {name: (tmp_path / name).read_bytes() for name in bodies} == bodies


def test_evidence_and_confidence_gating(tmp_path, capsys):
    directory = tmp_path / 'docs/strategy'
    directory.mkdir(parents=True)
    bodies = {'explicit.md': '**Status:** Accepted\n', 'ship.md': 'Shipped via PR #12\n',
              'draft.md': 'Draft proposal\nShipped via PR #12\n',
              'table.md': '| Shipped via PR #12 |\n', 'broken.md': '---\ninvalid\n'}
    for name, body in bodies.items():
        (directory / name).write_text(body)
    cmd_docs_backfill(tmp_path, apply=True)
    report = capsys.readouterr().out
    assert 'skipped: malformed front matter' in report
    assert (directory / 'explicit.md').read_text().startswith('---\nstatus: approved')
    assert (directory / 'ship.md').read_text() == bodies['ship.md']
    assert (directory / 'draft.md').read_text() == bodies['draft.md']
    assert (directory / 'table.md').read_text() == bodies['table.md']
    cmd_docs_backfill(tmp_path, apply=True, min_confidence='medium')
    assert (directory / 'ship.md').read_text().startswith('---\nstatus: implemented')
