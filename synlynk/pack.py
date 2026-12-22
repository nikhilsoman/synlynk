"""Dynamic task context pack generator using Graphify AST knowledge graph."""

import ast
import json
import os
import re
import sys
from pathlib import Path
from typing import Dict, Any, List, Optional, Set

from synlynk.graph_schema import CALL_RELATIONS, edges_with_relation, load_repo_graph
from synlynk.domain_pack_schema import DomainPackV2


_DOMAIN_SLICE_TOKENS = 1500


def pack_body(pack: str) -> str:
    """The pack minus its leading provenance lines. "" means no symbols matched."""
    lines = (pack or "").splitlines()
    while lines and (lines[0].startswith("> graph:") or lines[0].startswith("> ⚠ graph")):
        lines = lines[1:]
    return "\n".join(lines).strip()


def _with_provenance(
    body: str,
    repo_root: str,
    *,
    compact: bool = False,
    token_budget: int = 1500,
) -> str:
    from synlynk.graph_generation import graph_provenance, provenance_line

    header = provenance_line(graph_provenance(repo_root), compact=compact)
    if not body:
        return header
    return _cut_to_token_budget(f"{header}\n{body}", token_budget=token_budget)


def _cut_to_token_budget(text: str, token_budget: int = 1500) -> str:
    """Bound text payload to token budget (approx 4 chars per token).

    The truncation notice is part of the payload, so it is included in the
    character ceiling rather than appended after it.
    """
    max_chars = max(0, token_budget * 4)
    if len(text) <= max_chars:
        return text
    marker = f"[Context truncated to {token_budget} token budget]"
    content_chars = max(0, max_chars - len(marker) - 2)
    truncated = text[:content_chars].rsplit("\n", 1)[0]
    result = f"{truncated}\n\n{marker}"
    return result[:max_chars]


def _domain_task(graph: Dict[str, Any], task_id: str, story_title: str = "") -> Optional[Dict[str, Any]]:
    """Resolve a task entry from the graph using id, name, or title terms."""
    task_index = graph.get("task_index") or graph.get("tasks") or {}
    if not isinstance(task_index, dict):
        return None

    candidates = [(str(key), value) for key, value in task_index.items() if isinstance(value, dict)]
    requested = task_id.strip().lower()
    for key, value in candidates:
        if requested and (key.lower() == requested or str(value.get("id", "")).lower() == requested):
            return value

    for key, value in candidates:
        name = str(value.get("name") or value.get("title") or key).lower()
        if requested and (requested in name or name in requested):
            return value

    title_terms = set(_extract_keywords(story_title))
    if title_terms:
        ranked: List[tuple[int, Dict[str, Any]]] = []
        for key, value in candidates:
            identity = " ".join(
                (key, str(value.get("name") or ""), str(value.get("title") or ""), str(value.get("id") or ""))
            ).lower()
            description = str(value.get("description") or "").lower()
            identity_hits = sum(term in identity for term in title_terms)
            description_hits = sum(term in description for term in title_terms)
            if identity_hits or description_hits:
                ranked.append((identity_hits * 10 + description_hits, value))
        if ranked:
            return max(ranked, key=lambda item: item[0])[1]
    return None


def _domain_competencies(graph: Dict[str, Any], task: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Collect competency records from task data or referenced stack data."""
    competencies = task.get("competencies") or []
    if competencies:
        return [item for item in competencies if isinstance(item, dict)]

    stack_index = graph.get("stack_index") or graph.get("stacks") or {}
    if not isinstance(stack_index, dict):
        return []
    result: List[Dict[str, Any]] = []
    for stack_id in task.get("required_stacks") or []:
        stack = stack_index.get(stack_id)
        if isinstance(stack, dict):
            result.extend(item for item in stack.get("competencies", []) if isinstance(item, dict))
    return result


def extract_domain_context_slice(
    domaingraph: Any,
    task_id: str,
    story_title: str = "",
    max_tokens: int = _DOMAIN_SLICE_TOKENS,
    *,
    stage: str = "",
    stack: Optional[str] = None,
    repo_root: str = ".",
) -> str:
    """Render a compact domain-graph prior for one task.

    Missing, malformed, or unmatched domain graphs are intentionally a no-op:
    domain guidance must never disrupt the existing context-pack path.
    """
    if max_tokens <= 0:
        return ""
    if isinstance(domaingraph, DomainPackV2):
        if domaingraph.graph is not None and domaingraph.graph.nodes:
            from synlynk.domain_pack_query import query_domain_pack

            return query_domain_pack(
                domaingraph,
                stage=stage or task_id,
                task=story_title or task_id,
                stack=stack,
                budget=min(max_tokens, _DOMAIN_SLICE_TOKENS),
                repo_root=repo_root,
            )
        return ""
    graph = domaingraph
    if isinstance(domaingraph, (str, Path)):
        try:
            graph = json.loads(Path(domaingraph).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError, TypeError):
            return ""
    if not isinstance(graph, dict):
        return ""

    v4_candidate = graph.get("v4_pack") if isinstance(graph.get("v4_pack"), dict) else graph
    if isinstance(v4_candidate.get("graph"), dict) and v4_candidate["graph"].get("nodes"):
        from synlynk.domain_pack_query import query_domain_pack

        v4_rendered = query_domain_pack(
            v4_candidate,
            stage=stage or task_id,
            task=story_title or task_id,
            stack=stack,
            budget=min(max_tokens, _DOMAIN_SLICE_TOKENS),
            repo_root=repo_root,
        )
        if v4_rendered:
            return v4_rendered

    task = _domain_task(graph, task_id, story_title)
    if not task:
        return ""

    lines = ["### Domain Task Slice"]
    if story_title:
        lines.append(f"- **Task:** {story_title}")
    if task.get("name") or task.get("title"):
        lines.append(f"- **Guidance:** {task.get('name') or task.get('title')}")
    if task.get("description"):
        lines.append(f"- **Intent:** {task['description']}")
    if task.get("default_role"):
        lines.append(f"- **Role:** `{task['default_role']}`")
    if task.get("verification_command"):
        lines.append(f"- **Verify:** `{task['verification_command']}`")

    tools = list(task.get("tools") or [])
    if tools:
        lines.append(f"- **Tools:** {', '.join(f'`{tool}`' for tool in tools)}")

    competencies = _domain_competencies(graph, task)
    for competency in competencies:
        name = competency.get("name") or "competency"
        description = competency.get("description")
        lines.append(f"- **Competency `{name}`:** {description}" if description else f"- **Competency:** `{name}`")
        for rule in competency.get("rules") or []:
            lines.append(f"  - Rule: {rule}")
        for anti_pattern in competency.get("anti_patterns") or []:
            lines.append(f"  - Anti-pattern: {anti_pattern}")

    if "composition_sha256" in graph:
        max_tokens = min(max_tokens, _DOMAIN_SLICE_TOKENS)
        rendered = "\n".join(lines)
        if len(json.dumps(rendered, ensure_ascii=False)) <= max_tokens * 4:
            return rendered
        marker = f"[Context truncated to {max_tokens} token budget]"
        remaining = max_tokens * 4 - len(marker) - 6  # Quotes and two escaped newlines.
        kept = []
        for line in lines:
            remaining -= len(json.dumps(line, ensure_ascii=False))
            if remaining < 0:
                break
            kept.append(line)
        return "\n\n".join(("\n".join(kept), marker)) if kept else marker[:max_tokens * 4]
    return _cut_to_token_budget("\n".join(lines), token_budget=max_tokens)


def _enrich_domain_graph(graph: Dict[str, Any], repo_root: str) -> Dict[str, Any]:
    """Add validated pack task and stack guidance to a compact graph sidecar."""
    if "composition_sha256" in graph:
        return graph
    pack_meta = graph.get("pack") or {}
    domain_id = pack_meta.get("domain") if isinstance(pack_meta, dict) else None
    if not domain_id:
        return graph
    try:
        from synlynk.domain_pack_loader import _load_legacy_pack

        pack = _load_legacy_pack(str(domain_id), repo_root)
    except Exception:
        return graph
    if pack is None:
        return graph

    return _with_domain_guidance(graph, pack)


def _with_domain_guidance(graph: Dict[str, Any], pack: DomainPackV2) -> Dict[str, Any]:
    """Attach renderable task and stack guidance from an already resolved pack."""
    enriched = dict(graph)
    stack_index: Dict[str, Any] = {}
    for stack_id, stack in pack.stacks.items():
        stack_index[stack_id] = {
            "competencies": [
                {
                    "name": competency.name,
                    "description": competency.description,
                    "rules": list(competency.rules),
                    "anti_patterns": list(competency.anti_patterns),
                }
                for competency in stack.competencies
            ]
        }

    task_index: Dict[str, Any] = {}
    for function in pack.functions.values():
        for workflow in function.workflows.values():
            for task_id, task in workflow.tasks.items():
                task_index[task_id] = {
                    "name": task.name,
                    "description": task.description,
                    "default_role": task.default_role,
                    "required_stacks": list(task.required_stacks),
                    "verification_command": task.verification_command,
                    "tools": list(task.tools),
                }
    enriched["task_index"] = task_index
    enriched["stack_index"] = stack_index
    if pack.graph is not None and pack.graph.nodes:
        enriched["v4_pack"] = pack.to_dict()
    return enriched


def _extract_keywords(text: str) -> Set[str]:
    """Extract search tokens from task description."""
    stopwords = {
        "the", "and", "for", "with", "from", "that", "this", "when",
        "during", "after", "before", "into", "does", "what", "where", "which"
    }
    words = re.findall(r"[a-zA-Z0-9_]{3,}", text.lower())
    res = {w for w in words if w not in stopwords}
    return res if res else set(words)


def _compact_ast_signature(content: str, symbol_name: str) -> Optional[Dict[str, Any]]:
    """Parse Python code AST to extract compact definition line and 1-line docstring."""
    try:
        tree = ast.parse(content)
    except Exception:
        return None

    name = symbol_name.split("::")[-1].split(".")[-1]
    lines = content.splitlines()

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name:
            doc = ast.get_docstring(node) or ""
            doc_first_line = doc.strip().split("\n", 1)[0].strip()[:120] if doc else ""
            start_line = node.lineno
            sig_line = lines[start_line - 1].strip() if 0 < start_line <= len(lines) else f"def {node.name}(...)"
            return {"signature": sig_line, "docstring": doc_first_line, "line": start_line}
        elif isinstance(node, ast.ClassDef) and node.name == name:
            doc = ast.get_docstring(node) or ""
            doc_first_line = doc.strip().split("\n", 1)[0].strip()[:120] if doc else ""
            start_line = node.lineno
            sig_line = lines[start_line - 1].strip() if 0 < start_line <= len(lines) else f"class {node.name}:"
            return {"signature": sig_line, "docstring": doc_first_line, "line": start_line}
    return None


def _get_ast_signature(file_path: str, symbol_name: str) -> Optional[Dict[str, Any]]:
    """Parse Python AST to extract definition line, docstring, and line number."""
    if not os.path.isfile(file_path):
        return None
    try:
        content = Path(file_path).read_text(encoding="utf-8", errors="ignore")
    except Exception:
        return None
    return _compact_ast_signature(content, symbol_name)


def extract_symbol_signatures_and_tests(
    repo_root: str,
    symbols: List[str],
) -> Dict[str, Any]:
    """Extract signatures, docstrings, and related test files for a list of symbols."""
    results: Dict[str, Any] = {}
    tests_dir = Path(repo_root) / "tests"

    for sym in symbols:
        file_part = sym.split("::")[0] if "::" in sym else ""
        sym_name = sym.split("::")[-1] if "::" in sym else sym
        abs_file = os.path.join(repo_root, file_part) if file_part else ""

        sig_data = _get_ast_signature(abs_file, sym_name) if abs_file else None
        signature = sig_data["signature"] if sig_data else f"def/class {sym_name}"
        docstring = sig_data["docstring"] if sig_data else ""
        line_num = sig_data["line"] if sig_data else None

        # Discover matching tests
        found_tests: Set[str] = set()
        clean_name = sym_name.split(".")[-1]
        module_name = Path(file_part).stem if file_part else clean_name

        if tests_dir.is_dir():
            for tfile in tests_dir.glob("test_*.py"):
                trel = str(tfile.relative_to(repo_root))
                try:
                    tcontent = tfile.read_text(encoding="utf-8", errors="ignore")
                    if clean_name in tcontent or module_name in tcontent:
                        found_tests.add(trel)
                except Exception:
                    pass

        results[sym] = {
            "signature": signature,
            "docstring": docstring,
            "file": file_part,
            "line": line_num,
            "tests": sorted(found_tests),
        }
    return results


def synthesize_context_pack(
    repo_root: str,
    task_text: str = "",
    story_id: Optional[str] = None,
    token_budget: int = 1500,
) -> str:
    """Synthesize a rich AST context pack for a task or story."""
    graph = load_repo_graph(repo_root)
    if graph is None:
        return _with_provenance("", repo_root, token_budget=token_budget)
    nodes = graph.nodes
    edges = edges_with_relation(graph, CALL_RELATIONS)

    if not nodes:
        return _with_provenance("", repo_root, token_budget=token_budget)

    query_text = task_text or ""
    if story_id:
        query_text += f" {story_id}"
        try:
            from synlynk import _get_db
            conn = _get_db()
            row = conn.execute(
                "SELECT title FROM stories WHERE story_id = ?",
                (story_id,),
            ).fetchone()
            if row and row[0]:
                query_text += f" {row[0]}"
            conn.close()
        except Exception as exc:
            from synlynk.dispatch import _warn_context_build_failure
            _warn_context_build_failure("graph pack story lookup", str(exc), repo_root)

    keywords = _extract_keywords(query_text)
    if not keywords and not task_text:
        return _with_provenance("", repo_root, token_budget=token_budget)

    from synlynk.graph_cache import lookup_traversal, render_cached_pack

    cached = lookup_traversal(repo_root, keywords)
    if cached:
        return _with_provenance(
            render_cached_pack(cached, token_budget=token_budget),
            repo_root,
            token_budget=token_budget,
        )

    # Score nodes by keyword matches
    scored_nodes = []
    for node in nodes:
        label = str(node.get("label") or "").lower()
        node_id = str(node.get("id") or "").lower()
        file_path = str(node.get("file") or "").lower()
        doc = str(node.get("docstring") or node.get("desc") or "").lower()

        score = 0
        for kw in keywords:
            if kw in label:
                score += 4
            elif kw in node_id:
                score += 3
            elif kw in file_path:
                score += 2
            elif kw in doc:
                score += 1
        if score > 0:
            scored_nodes.append((score, node))

    scored_nodes.sort(key=lambda x: x[0], reverse=True)
    top_nodes = [n for _, n in scored_nodes[:8]]

    if not top_nodes:
        return _with_provenance("", repo_root, token_budget=token_budget)

    # Build caller and callee maps
    inbound: Dict[str, List[dict]] = {}
    outbound: Dict[str, List[dict]] = {}
    node_by_id = {str(n.get("id")): n for n in nodes}

    for edge in edges:  # CALL_RELATIONS only (gh:#5658)
        src = str(edge.get("source"))
        tgt = str(edge.get("target"))
        if tgt in node_by_id:
            inbound.setdefault(tgt, []).append(node_by_id.get(src, {"label": src, "file": ""}))
        if src in node_by_id:
            outbound.setdefault(src, []).append(node_by_id.get(tgt, {"label": tgt, "file": ""}))

    # Extract primary communities / subsystems
    subsystems: List[str] = []
    seen_subs: Set[str] = set()
    for node in top_nodes:
        comm_name = node.get("community_name")
        if not comm_name:
            file_str = node.get("file", "")
            comm_name = file_str or node.get("label", "Unknown Subsystem")
        if comm_name and comm_name not in seen_subs:
            seen_subs.add(comm_name)
            subsystems.append(comm_name)

    # Collect suggested test targets
    test_files: Set[str] = set()
    for node in top_nodes:
        file_str = node.get("file", "")
        if "test" in file_str:
            test_files.add(file_str)
        nid = str(node.get("id"))
        for caller in inbound.get(nid, []):
            cfile = caller.get("file", "")
            if "test" in cfile:
                test_files.add(cfile)

    lines = [
        "## Task Context Pack (Generated via AST Knowledge Graph)",
        "",
        "### Primary Subsystems & Communities",
    ]
    for sub in subsystems[:4]:
        lines.append(f"- **Subsystem:** `{sub}`")

    lines.append("")
    lines.append("### Target Symbols & Interfaces")
    
    # Extract signatures for top nodes
    sym_ids = [str(n.get("id")) for n in top_nodes]
    extracted_sigs = extract_symbol_signatures_and_tests(repo_root, sym_ids)

    for node in top_nodes:
        nid = str(node.get("id"))
        info = extracted_sigs.get(nid, {})
        label = node.get("label") or node.get("id")
        file_str = node.get("file", "") or info.get("file", "")
        line_num = node.get("line") or info.get("line")
        loc = f"{file_str}:L{line_num}" if line_num else file_str
        loc_str = f" [{loc}]" if loc else ""
        sig = info.get("signature") or node.get("signature")
        doc = info.get("docstring") or node.get("docstring") or node.get("desc")

        if sig:
            lines.append(f"- `{sig}`{loc_str}")
        else:
            lines.append(f"- `{label}`{loc_str}")

        if doc:
            first_line = doc.strip().split("\n", 1)[0][:140]
            lines.append(f"  *{first_line}*")

        callers = inbound.get(nid, [])
        if callers:
            lines.append("  - Inbound Callers:")
            for c in callers[:5]:
                clabel = c.get("label") or c.get("id")
                cfile = c.get("file", "")
                cline = c.get("line")
                cloc = f"{cfile}:L{cline}" if cline else cfile
                cloc_str = f" [{cloc}]" if cloc else ""
                lines.append(f"    - `{clabel}`{cloc_str}")

        callees = outbound.get(nid, [])
        if callees:
            lines.append("  - Dependencies / Callees:")
            for d in callees[:5]:
                dlabel = d.get("label") or d.get("id")
                dfile = d.get("file", "")
                dline = d.get("line")
                dloc = f"{dfile}:L{dline}" if dline else dfile
                dloc_str = f" [{dloc}]" if dloc else ""
                lines.append(f"    - `{dlabel}`{dloc_str}")

        # Add tests found for this symbol
        for tf in info.get("tests", []):
            test_files.add(tf)

    if test_files:
        lines.append("")
        lines.append("### Suggested Verification Test Targets")
        for tf in sorted(test_files)[:5]:
            lines.append(f"- `pytest {tf}`")

    result = "\n".join(lines)
    return _with_provenance(result, repo_root, token_budget=token_budget)


def synthesize_sub3k_context_pack(
    repo_root: str,
    task_text: str = "",
    story_id: Optional[str] = None,
    max_tokens: int = 3000,
) -> str:
    """Synthesize high-density, AST-compacted task context pack bounded strictly <= max_tokens."""
    graph = load_repo_graph(repo_root)
    if graph is None:
        return _with_provenance("", repo_root, compact=True, token_budget=max_tokens)
    nodes = graph.nodes
    if not nodes:
        return _with_provenance("", repo_root, compact=True, token_budget=max_tokens)

    query_text = task_text or ""
    if story_id:
        query_text += f" {story_id}"
        try:
            from synlynk import _get_db
            conn = _get_db()
            row = conn.execute("SELECT title FROM stories WHERE story_id = ?", (story_id,)).fetchone()
            if row and row[0]:
                query_text += f" {row[0]}"
            conn.close()
        except Exception:
            pass

    keywords = _extract_keywords(query_text)
    if not keywords and not task_text:
        return _with_provenance("", repo_root, compact=True, token_budget=max_tokens)

    # Score nodes by keyword matches
    scored_nodes = []
    for node in nodes:
        label = str(node.get("label") or "").lower()
        node_id = str(node.get("id") or "").lower()
        file_path = str(node.get("file") or "").lower()
        doc = str(node.get("docstring") or node.get("desc") or "").lower()

        score = 0
        for kw in keywords:
            if kw in label:
                score += 5
            elif kw in node_id:
                score += 3
            elif kw in file_path:
                score += 2
            elif kw in doc:
                score += 1
        if score > 0:
            scored_nodes.append((score, node))

    scored_nodes.sort(key=lambda x: x[0], reverse=True)
    top_nodes = [n for _, n in scored_nodes[:6]]

    if not top_nodes:
        return _with_provenance("", repo_root, compact=True, token_budget=max_tokens)

    # Domain guidance is an optional sidecar.  It is rendered before the
    # final envelope cut so the overall sub-3k ceiling remains authoritative.
    from synlynk.domain_pack_activation import resolve

    active = resolve(repo_root)
    if active.managed:
        domain_graph = active.generation["graph"] if active.generation else None
    else:
        domain_graph_path = Path(repo_root) / ".synlynk" / "domaingraph.json"
        try:
            domain_graph = json.loads(domain_graph_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            domain_graph = None
        if isinstance(domain_graph, dict):
            domain_graph = _enrich_domain_graph(domain_graph, repo_root)
    domain_slice = extract_domain_context_slice(
        domain_graph,
        task_id="",
        story_title=task_text,
        max_tokens=_DOMAIN_SLICE_TOKENS,
        repo_root=repo_root,
    ) if domain_graph else ""

    # Extract primary communities / subsystems
    subsystems: List[str] = []
    seen_subs: Set[str] = set()
    for node in top_nodes:
        comm_name = node.get("community_name")
        if not comm_name:
            file_str = node.get("file", "")
            comm_name = file_str or node.get("label", "Unknown Subsystem")
        if comm_name and comm_name not in seen_subs:
            seen_subs.add(comm_name)
            subsystems.append(comm_name)

    from synlynk.impact import slice_1hop_impact

    # Extract compact signatures and 1-hop impact for top nodes
    sym_ids = [str(n.get("id")) for n in top_nodes]
    extracted_sigs = extract_symbol_signatures_and_tests(repo_root, sym_ids)

    lines = [
        "## Task Context Pack (Generated via AST Knowledge Graph)",
        "",
        "### Primary Subsystems & Communities",
    ]
    for sub in subsystems[:4]:
        lines.append(f"- **Subsystem:** `{sub}`")

    lines.append("")
    lines.append("### Target Symbols & Compact Interfaces")

    all_callers: Dict[str, str] = {}
    all_callees: Dict[str, str] = {}
    all_tests: Set[str] = set()

    for node in top_nodes:
        nid = str(node.get("id"))
        info = extracted_sigs.get(nid, {})
        label = node.get("label") or node.get("id")
        file_str = node.get("file", "") or info.get("file", "")
        line_num = node.get("line") or info.get("line")
        loc = f"{file_str}:L{line_num}" if line_num else file_str
        loc_str = f" [{loc}]" if loc else ""
        sig = info.get("signature") or node.get("signature")
        doc = info.get("docstring") or node.get("docstring") or node.get("desc")

        if sig:
            lines.append(f"- `{sig}`{loc_str}")
        else:
            lines.append(f"- `{label}`{loc_str}")

        if doc:
            lines.append(f"  *{doc}*")

        # Query 1-hop impact slice
        slice_res = slice_1hop_impact(repo_root, label or nid, max_callers=3, max_callees=3, max_tests=3)
        for c in slice_res.get("inbound_callers", []):
            cid = str(c.get("id") or c.get("label"))
            cfile = c.get("file", "")
            all_callers[cid] = f" [{cfile}]" if cfile else ""
        for d in slice_res.get("outbound_callees", []):
            did = str(d.get("id") or d.get("label"))
            dfile = d.get("file", "")
            all_callees[did] = f" [{dfile}]" if dfile else ""
        for t in slice_res.get("associated_tests", []):
            tf = t.get("file", "")
            if tf:
                all_tests.add(tf)
        for tf in info.get("tests", []):
            all_tests.add(tf)

    if all_callers or all_callees:
        lines.append("")
        lines.append("### Blast Radius & Dependencies")
        if all_callers:
            lines.append("- Inbound Callers:")
            for cid, cloc in list(all_callers.items())[:5]:
                lines.append(f"  - `{cid}`{cloc}")
        if all_callees:
            lines.append("- Outbound Callees:")
            for did, dloc in list(all_callees.items())[:5]:
                lines.append(f"  - `{did}`{dloc}")

    if all_tests:
        lines.append("")
        lines.append("### Suggested Verification Test Targets")
        for tf in sorted(all_tests)[:5]:
            lines.append(f"- `pytest {tf}`")

    if domain_slice:
        lines.extend(["", domain_slice])

    result = "\n".join(lines)
    return _with_provenance(result, repo_root, compact=True, token_budget=max_tokens)


def cmd_pack(args) -> int:
    """CLI handler for `synlynk pack <query-or-story>`, `pack query`, and `pack explain`."""
    target = (getattr(args, "target", None) or "").strip()
    if not target:
        print("Error: target is required (task description, story ID, 'query', or 'explain')", file=sys.stderr)
        return 2
    if target == "query":
        from synlynk.domain_pack_query import cmd_pack_query

        return cmd_pack_query(args)
    if target == "explain":
        from synlynk.domain_pack_query import cmd_pack_explain

        return cmd_pack_explain(args)

    repo_root = getattr(args, "repo_root", ".") or "."
    story_id = target if target.startswith("story-") else None
    task_text = "" if story_id else target
    budget = getattr(args, "budget", None) or 3000
    inspect_mode = getattr(args, "inspect", False)

    pack = synthesize_sub3k_context_pack(
        repo_root=repo_root,
        task_text=task_text,
        story_id=story_id,
        max_tokens=budget,
    )
    if not pack_body(pack):
        pack = synthesize_context_pack(
            repo_root=repo_root,
            task_text=task_text,
            story_id=story_id,
            token_budget=budget,
        )

    if not pack_body(pack):
        print("No matching knowledge graph symbols found or graphify index not present.")
        if pack:
            print(pack)
        return 0

    if inspect_mode:
        token_est = len(pack) // 4
        status = "PASSED" if token_est <= budget else "EXCEEDED"
        print("=== Sub-3k Task Context Pack Inspection ===")
        print(f"Target: {target}")
        print(f"Total Estimated Tokens: {token_est} / {budget} ({status})")
        print("\nPayload:")
        print(pack)
        return 0

    print(pack)
    return 0
