import json

import pytest


def _write(root, path, content=""):
    file = root / path
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(content, encoding="utf-8")


def test_markdown_findings(tmp_path):
    from synlynk.docs_links import scan

    _write(tmp_path, "docs/exists here.md")
    _write(tmp_path, "docs/book/skip.md", "[skip](missing.md)")
    _write(tmp_path, "docs/blog/assets/post.png")
    _write(tmp_path, "docs/blog/post.md", "![image](assets/missing.png)")
    _write(tmp_path, "docs/links.md", """
[exists](exists%20here.md#heading)
[external](https://example.com) [mail](mailto:x@example.com) [anchor](#heading)
[site root](/guide/page)
```md
[skip](missing.md)
```
[missing](missing.md) [reference][ref]
[ref]: another.md
[worktree](/Users/example/dev/synlynk-wt/old/docs/file.md)
[worktree](/Users/example/dev/worktrees/job/docs/file.md)
[worktree](/Users/example/dev/.worktrees/job/docs/file.md)
""")
    assert [(item.category, item.target) for item in scan(tmp_path)] == [
        ("relative link", "missing.md"),
        ("relative link", "another.md"),
        ("absolute path", "/Users/example/dev/synlynk-wt/old/docs/file.md"),
        ("absolute path", "/Users/example/dev/worktrees/job/docs/file.md"),
        ("absolute path", "/Users/example/dev/.worktrees/job/docs/file.md"),
    ]


def test_plan_inputs_are_repo_relative(tmp_path):
    from synlynk.docs_links import scan

    _write(tmp_path, "synlynk/exists.py")
    _write(tmp_path, "docs/superpowers/plans/example.md", """
**Inputs:** nightly ops after reap/windowed sentinel
- `synlynk/exists.py`
- `synlynk/missing.py` - required
- synlynk/bare.py
- <synlynk/explicit-directory>

## Tasks
- `synlynk/skip.py`
""")
    assert [(item.category, item.target) for item in scan(tmp_path)] == [
        ("Inputs path", "synlynk/missing.py"),
        ("Inputs path", "synlynk/bare.py"),
        ("Inputs path", "synlynk/explicit-directory"),
    ]


@pytest.mark.parametrize("json_output", [False, True])
def test_observe_cli(tmp_path, monkeypatch, capsys, json_output):
    import synlynk

    _write(tmp_path, "project-docs/example.md", "\n".join(
        f"[broken](missing-{index}.md)" for index in range(21)
    ))
    monkeypatch.setattr(synlynk, "_working_tree_root", lambda: str(tmp_path))
    with pytest.raises(SystemExit) as result:
        synlynk.main(["docs", "links"] + (["--json"] if json_output else []))
    assert result.value.code == 0
    output = capsys.readouterr().out
    if json_output:
        assert len(json.loads(output)["findings"]) == 21
    else:
        assert "relative link=21" in output
        assert "missing-19.md" in output
        assert "missing-20.md" not in output


def test_doctor_check_is_advisory(tmp_path, monkeypatch, capsys):
    import synlynk
    from synlynk.doctor import HEALTH_CHECKS, cmd_doctor

    _write(tmp_path, "docs/example.md", "[missing](missing.md)")
    monkeypatch.setattr(synlynk, "_working_tree_root", lambda: str(tmp_path))
    checks = [check for check in HEALTH_CHECKS if check.__name__ == "_hc_docs_links"]
    assert len(checks) == 1
    assert cmd_doctor(checks=checks) == 0
    output = capsys.readouterr().out
    assert sum("docs links:" in line for line in output.splitlines()) == 1
    assert "1 advisory warning" in output
