"""Graph-first retrieval and explanation for Domain Pack v4 (story G2)."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

from synlynk.domain_pack_loader import load_builtin_pack, load_domain_pack, load_workspace_pack
from synlynk.domain_pack_schema import (
    DomainPackV2,
    GraphDefinition,
    GraphEdge,
    GraphNode,
    ValidationError,
    validate_pack_dict,
)


_DEFAULT_QUERY_BUDGET = 1500
_TIER0_SPINE_RATIO = 800 / 1500
_CONTENT_NODE_TYPES = frozenset({"concept", "practice", "pattern", "anti_pattern", "tool", "decision"})
_EXPLAIN_DETAIL_TYPES = frozenset({"decision", "practice", "anti_pattern"})
_STAGES = ("orient", "design", "build", "test", "ship", "operate")
_STOPWORDS = frozenset({
    "the", "and", "for", "with", "from", "that", "this", "when",
    "during", "after", "before", "into", "does", "what", "where", "which",
    "implement", "create", "build", "add", "use", "using", "task", "story",
})


def _extract_query_keywords(text: str) -> Set[str]:
    words = re.findall(r"[a-zA-Z0-9_]{2,}", (text or "").lower())
    filtered = {w for w in words if w not in _STOPWORDS}
    return filtered if filtered else set(words)


def _resolve_pack(pack_or_domain: Any, repo_root: str = ".") -> Optional[DomainPackV2]:
    if isinstance(pack_or_domain, DomainPackV2):
        return pack_or_domain
    if isinstance(pack_or_domain, dict):
        try:
            return validate_pack_dict(pack_or_domain)
        except ValidationError:
            return None
    if isinstance(pack_or_domain, str) and pack_or_domain.strip():
        return load_domain_pack(pack_or_domain.strip(), repo_root)
    return None


def _resolve_stage(stage: str, task: str) -> str:
    cleaned = (stage or "").strip().lower()
    if cleaned:
        return cleaned
    task_tokens = set(re.findall(r"[a-zA-Z0-9_]+", (task or "").lower()))
    for candidate in _STAGES:
        if candidate in task_tokens:
            return candidate
    return ""


def _resolve_stacks(
    pack: DomainPackV2,
    stack: Optional[str],
    task: str,
    repo_root: str,
) -> List[str]:
    if stack and stack.strip():
        return [item.strip() for item in stack.split(",") if item.strip()]

    if repo_root:
        try:
            from synlynk.domaingraph import _active_stacks

            detected = sorted(_active_stacks(Path(repo_root), pack).keys())
            if detected:
                return detected
        except Exception:
            pass

    task_lower = (task or "").lower()
    inferred: List[str] = []
    for stack_id, stack_def in pack.stacks.items():
        tokens = {
            stack_id.lower(),
            stack_def.name.lower(),
            stack_def.ecosystem.lower(),
        } - {""}
        if any(tok in task_lower for tok in tokens):
            inferred.append(stack_id)
    return inferred


def _node_matches_stage(node: GraphNode, stage: str, applies_at_targets: Dict[str, Set[str]]) -> bool:
    if not stage:
        return True
    if node.stage == stage:
        return True
    targets = applies_at_targets.get(node.id, set())
    return f"stage:{stage}" in targets or stage in targets


def _task_keyword_hits(node: GraphNode, keywords: Set[str]) -> int:
    if not keywords:
        return 0
    haystack = " ".join([
        node.id,
        node.claim,
        node.why,
        node.applies_when,
        " ".join(node.stacks),
        " ".join(node.steps),
    ]).lower()
    return sum(1 for kw in keywords if kw in haystack)


def _build_indexes(graph: GraphDefinition) -> Tuple[
    Dict[str, Set[str]],
    Dict[str, List[Tuple[str, GraphEdge]]],
    Dict[str, List[str]],
    Dict[str, List[str]],
]:
    applies_at_targets: Dict[str, Set[str]] = {}
    adjacency: Dict[str, List[Tuple[str, GraphEdge]]] = {}
    cites_targets: Dict[str, List[str]] = {}
    requires_targets: Dict[str, List[str]] = {}

    for edge in graph.edges:
        if edge.type == "applies_at":
            applies_at_targets.setdefault(edge.source, set()).add(edge.target)
        elif edge.type == "cites":
            cites_targets.setdefault(edge.source, []).append(edge.target)
        else:
            adjacency.setdefault(edge.source, []).append((edge.target, edge))
            adjacency.setdefault(edge.target, []).append((edge.source, edge))
            if edge.type == "requires":
                requires_targets.setdefault(edge.source, []).append(edge.target)

    return applies_at_targets, adjacency, cites_targets, requires_targets


def _expand_1_to_2_hops(
    seeds: Set[str],
    adjacency: Dict[str, List[Tuple[str, GraphEdge]]],
    nodes: Dict[str, GraphNode],
) -> Tuple[Dict[str, int], Dict[str, float]]:
    """Return hop distance (0..2) and best path edge weight for reachable content nodes."""
    hops: Dict[str, int] = {nid: 0 for nid in seeds}
    weights: Dict[str, float] = {nid: 1.0 for nid in seeds}

    frontier: List[str] = sorted(seeds)
    for hop in (1, 2):
        next_frontier: List[str] = []
        for src in frontier:
            base_weight = weights[src]
            for neighbor, edge in adjacency.get(src, []):
                node = nodes.get(neighbor)
                if node is None or node.type not in _CONTENT_NODE_TYPES:
                    continue
                path_weight = base_weight * edge.weight
                if neighbor not in hops:
                    hops[neighbor] = hop
                    weights[neighbor] = path_weight
                    next_frontier.append(neighbor)
                elif hops[neighbor] == hop and path_weight > weights[neighbor]:
                    weights[neighbor] = path_weight
        frontier = sorted(set(next_frontier))
    return hops, weights


def _score_node(
    node: GraphNode,
    *,
    stage: str,
    target_stacks: Sequence[str],
    edge_weight: float,
    applies_at_targets: Dict[str, Set[str]],
    keywords: Set[str],
) -> Tuple[float, int]:
    if not stage or _node_matches_stage(node, stage, applies_at_targets):
        stage_fit = 1.0
    elif not node.stage:
        stage_fit = 0.5
    else:
        stage_fit = 0.2

    if not target_stacks:
        stack_fit = 1.0
    elif set(node.stacks) & set(target_stacks):
        stack_fit = 1.0
    elif not node.stacks:
        stack_fit = 0.7
    else:
        stack_fit = 0.1

    score = stage_fit * stack_fit * node.confidence * edge_weight * node.criticality
    hits = _task_keyword_hits(node, keywords)
    return score, hits


def _format_citation(
    node: GraphNode,
    graph: GraphDefinition,
    cites_targets: Dict[str, List[str]],
) -> str:
    refs: List[str] = []
    for source_id in cites_targets.get(node.id, []):
        source_node = graph.nodes.get(source_id)
        if source_node and source_node.anchor:
            anchor = source_node.anchor.lstrip("§")
            refs.append(f"{source_id}§{anchor}")
        else:
            refs.append(source_id)
    prefix = f"[{node.id} -> {', '.join(refs)}]" if refs else f"[{node.id}]"
    if node.why:
        return f"{prefix} {node.claim} - {node.why}"
    return f"{prefix} {node.claim}"


def _format_node_lines(
    node: GraphNode,
    graph: GraphDefinition,
    cites_targets: Dict[str, List[str]],
) -> List[str]:
    lines = [f"- {_format_citation(node, graph, cites_targets)}"]
    if node.type in _EXPLAIN_DETAIL_TYPES:
        if node.not_when:
            lines.append(f"  - not_when: {node.not_when}")
        if node.tradeoff:
            lines.append(f"  - tradeoff: {node.tradeoff}")
    elif node.not_when:
        lines.append(f"  - not_when: {node.not_when}")

    if node.verify is not None:
        verify_detail = node.verify.verification_command or node.verify.name
        if verify_detail:
            lines.append(f"  - verify: `{verify_detail}`")
    return lines


def _order_prerequisites_first(
    node_ids: Sequence[str],
    requires_targets: Dict[str, List[str]],
    allowed_set: Set[str],
) -> List[str]:
    ordered: List[str] = []
    visited: Set[str] = set()
    visiting: Set[str] = set()

    def _visit(nid: str) -> None:
        if nid in visited or nid in visiting or nid not in allowed_set:
            return
        visiting.add(nid)
        for prereq in requires_targets.get(nid, []):
            _visit(prereq)
        visiting.remove(nid)
        visited.add(nid)
        ordered.append(nid)

    for nid in node_ids:
        _visit(nid)
    return ordered


def _collect_with_prerequisites(
    seed_ids: Iterable[str],
    requires_targets: Dict[str, List[str]],
    candidate_set: Set[str],
) -> Set[str]:
    collected: Set[str] = set()
    stack = [nid for nid in seed_ids if nid in candidate_set]
    while stack:
        current = stack.pop()
        if current in collected:
            continue
        collected.add(current)
        for prereq in requires_targets.get(current, []):
            if prereq in candidate_set and prereq not in collected:
                stack.append(prereq)
    return collected


def query_domain_pack(
    pack_or_domain: Any,
    *,
    stage: str = "",
    task: str = "",
    stack: Optional[str] = None,
    budget: int = _DEFAULT_QUERY_BUDGET,
    repo_root: str = ".",
) -> str:
    """Query a Domain Pack v4 grounding graph and return a budgeted context slice."""
    if budget <= 0:
        return ""

    pack = _resolve_pack(pack_or_domain, repo_root=repo_root)
    if pack is None or pack.graph is None or not pack.graph.nodes:
        return ""

    graph = pack.graph
    resolved_stage = _resolve_stage(stage, task)
    target_stacks = _resolve_stacks(pack, stack, task, repo_root)
    keywords = _extract_query_keywords(task)

    applies_at_targets, adjacency, cites_targets, requires_targets = _build_indexes(graph)
    content_nodes = {
        nid: node for nid, node in graph.nodes.items() if node.type in _CONTENT_NODE_TYPES
    }
    if not content_nodes:
        return ""

    seeds: Set[str] = set()
    for nid, node in content_nodes.items():
        stage_match = bool(resolved_stage) and _node_matches_stage(node, resolved_stage, applies_at_targets)
        task_match = _task_keyword_hits(node, keywords) > 0
        if stage_match or task_match:
            seeds.add(nid)
    if not seeds:
        seeds = {nid for nid, node in content_nodes.items() if not node.stage} or set(content_nodes.keys())

    hops, edge_weights = _expand_1_to_2_hops(seeds, adjacency, graph.nodes)
    candidate_ids = set(hops.keys())

    scores: Dict[str, Tuple[float, int, int, str]] = {}
    for nid in candidate_ids:
        node = content_nodes[nid]
        score, hits = _score_node(
            node,
            stage=resolved_stage,
            target_stacks=target_stacks,
            edge_weight=edge_weights[nid],
            applies_at_targets=applies_at_targets,
            keywords=keywords,
        )
        # Sort key: higher score, more task hits, fewer hops, stable ID.
        scores[nid] = (score, hits, -hops[nid], nid)

    ranked_ids = sorted(
        candidate_ids,
        key=lambda nid: (-scores[nid][0], -scores[nid][1], -scores[nid][2], nid),
    )

    mandatory_seeds: List[str] = []
    for nid in ranked_ids:
        node = content_nodes[nid]
        stage_ok = not resolved_stage or _node_matches_stage(node, resolved_stage, applies_at_targets) or not node.stage
        stack_ok = not target_stacks or not node.stacks or bool(set(node.stacks) & set(target_stacks))
        if (node.type == "anti_pattern" or node.verify is not None) and stage_ok and stack_ok:
            mandatory_seeds.append(nid)

    tier0_char_limit = min(budget * 4, max(1, int(budget * _TIER0_SPINE_RATIO) * 4))
    total_char_limit = budget * 4

    has_unverified = any(
        graph.nodes[src].status in ("unverified", "expired", "drifted")
        for nid in candidate_ids
        for src in cites_targets.get(nid, [])
        if src in graph.nodes
    )

    header_lines = [
        f"### Domain Grounding: `{pack.domain}`"
        + (f" | stage: `{resolved_stage}`" if resolved_stage else "")
        + (f" | stacks: {', '.join(f'`{s}`' for s in target_stacks)}" if target_stacks else "")
    ]
    if has_unverified:
        header_lines.append("- Note: one or more cited sources are unverified/expired (offline mode)")

    mandatory_with_prereqs = _order_prerequisites_first(
        mandatory_seeds,
        requires_targets,
        candidate_ids,
    )
    remaining_ids = [nid for nid in ranked_ids if nid not in set(mandatory_with_prereqs)]
    ordered_pool = _order_prerequisites_first(
        mandatory_with_prereqs + remaining_ids,
        requires_targets,
        candidate_ids,
    )

    mandatory_set = set(mandatory_with_prereqs)
    selected: List[str] = []
    selected_set: Set[str] = set()

    def _rendered_size(node_list: Sequence[str]) -> int:
        index_line = f"- Spine index: {', '.join(node_list[:8])}" if node_list else ""
        body_lines = list(header_lines)
        if index_line:
            body_lines.append(index_line)
        for item_id in node_list:
            body_lines.extend(_format_node_lines(content_nodes[item_id], graph, cites_targets))
        return len("\n".join(body_lines))

    # Pass 1: Tier-0 spine (mandatory anti-patterns, verify nodes, prerequisites, and top rules).
    for nid in mandatory_with_prereqs:
        trial = _order_prerequisites_first(selected + [nid], requires_targets, candidate_ids)
        if _rendered_size(trial) <= total_char_limit or not selected:
            selected = trial
            selected_set = set(selected)

    for nid in ordered_pool:
        if nid in selected_set:
            continue
        needed = _collect_with_prerequisites([nid], requires_targets, candidate_ids) - selected_set
        trial = _order_prerequisites_first(selected + sorted(needed), requires_targets, candidate_ids)
        if _rendered_size(trial) <= tier0_char_limit:
            selected = trial
            selected_set = set(selected)

    # Pass 2: Tier-1 expansion up to full token budget.
    for nid in ordered_pool:
        if nid in selected_set:
            continue
        needed = _collect_with_prerequisites([nid], requires_targets, candidate_ids) - selected_set
        trial = _order_prerequisites_first(selected + sorted(needed), requires_targets, candidate_ids)
        if _rendered_size(trial) <= total_char_limit:
            selected = trial
            selected_set = set(selected)

    if not selected:
        # Ensure at least the top-ranked node fits within tight budgets.
        selected = [ranked_ids[0]]

    final_lines = list(header_lines)
    final_lines.append(f"- Spine index: {', '.join(selected[:8])}")
    for nid in selected:
        final_lines.extend(_format_node_lines(content_nodes[nid], graph, cites_targets))

    rendered = "\n".join(final_lines)
    if len(rendered) > total_char_limit:
        rendered = rendered[:total_char_limit].rsplit("\n", 1)[0] or rendered[:total_char_limit]
    return rendered


def _find_pack_for_node(node_id: str, domain: Optional[str], repo_root: str) -> Optional[DomainPackV2]:
    if domain:
        return _resolve_pack(domain, repo_root=repo_root)

    candidate_domains: List[str] = []
    for directory in (Path(repo_root) / ".synlynk" / "packs", Path(__file__).parent / "packs"):
        if directory.is_dir():
            for path in sorted(directory.glob("*.json")):
                candidate_domains.append(path.stem)

    seen: Set[str] = set()
    for dom in candidate_domains:
        if dom in seen:
            continue
        seen.add(dom)
        pack = load_workspace_pack(repo_root, dom) or load_builtin_pack(dom)
        if pack and pack.graph and node_id in pack.graph.nodes:
            return pack
    return None


def explain_node(
    pack_or_domain: Any,
    node_id: str,
    *,
    repo_root: str = ".",
) -> str:
    """Render full human-driver explanation for a single Domain Pack v4 node."""
    pack = (
        _resolve_pack(pack_or_domain, repo_root=repo_root)
        if pack_or_domain is not None
        else _find_pack_for_node(node_id, None, repo_root)
    )
    if pack is None or pack.graph is None or node_id not in pack.graph.nodes:
        return ""

    graph = pack.graph
    node = graph.nodes[node_id]
    lines = [
        f"## {node.id} ({node.type})",
        f"- **Domain:** `{pack.domain}`",
    ]
    if node.stage:
        lines.append(f"- **Stage:** `{node.stage}`")
    if node.stacks:
        lines.append(f"- **Stacks:** {', '.join(f'`{s}`' for s in node.stacks)}")
    if node.claim:
        lines.append(f"- **Claim:** {node.claim}")
    lines.append(f"- **Why:** {node.why or '(none)'}")
    if node.applies_when:
        lines.append(f"- **Applies when:** {node.applies_when}")
    lines.append(f"- **Not when:** {node.not_when or '(none)'}")
    lines.append(f"- **Tradeoff:** {node.tradeoff or '(none)'}")

    if node.steps:
        lines.append("- **Steps:**")
        for idx, step in enumerate(node.steps, start=1):
            lines.append(f"  {idx}. {step}")

    if node.verify is not None:
        cmd = node.verify.verification_command or node.verify.name
        lines.append(f"- **Verify:** `{cmd}` (role: `{node.verify.default_role}`)")

    citations = [e for e in graph.edges if e.source == node_id and e.type == "cites"]
    if citations:
        lines.append("- **Sources:**")
        for edge in citations:
            src = graph.nodes.get(edge.target)
            if src:
                anchor = f"§{src.anchor.lstrip('§')}" if src.anchor else ""
                lines.append(f"  - [{src.id}{anchor}] {src.title} ({src.url}) [{src.status or 'unknown'}]")

    related = [e for e in graph.edges if e.source == node_id and e.type != "cites"]
    if related:
        lines.append("- **Edges:**")
        for edge in related:
            lines.append(f"  - {edge.type} -> {edge.target} (weight={edge.weight})")

    return "\n".join(lines)


def cmd_pack_query(args: Any) -> int:
    """CLI handler for `synlynk pack query`."""
    domain = (getattr(args, "domain", None) or "").strip()
    if not domain:
        print("Error: --domain is required for `synlynk pack query`", file=sys.stderr)
        return 2
    stage = getattr(args, "stage", None) or ""
    task = getattr(args, "task", None) or ""
    stack = getattr(args, "stack", None)
    budget = getattr(args, "budget", None) or _DEFAULT_QUERY_BUDGET
    repo_root = getattr(args, "repo_root", ".") or "."

    result = query_domain_pack(
        domain,
        stage=stage,
        task=task,
        stack=stack,
        budget=budget,
        repo_root=repo_root,
    )
    if not result:
        print(f"No matching v4 grounding nodes found for domain '{domain}'.")
        return 1
    print(result)
    return 0


def cmd_pack_explain(args: Any) -> int:
    """CLI handler for `synlynk pack explain <node>`."""
    node_id = getattr(args, "node_id", None) or ""
    domain = getattr(args, "domain", None)
    repo_root = getattr(args, "repo_root", ".") or "."

    if not node_id:
        print("Error: node ID is required for `synlynk pack explain <node>`")
        return 1

    explanation = explain_node(domain, node_id, repo_root=repo_root)
    if not explanation:
        print(f"Node '{node_id}' not found.")
        return 1
    print(explanation)
    return 0
