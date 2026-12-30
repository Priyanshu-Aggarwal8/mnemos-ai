"""Compile Visual Agent Builder graph_json into executable harness branches & node trace maps."""
from __future__ import annotations

import json
from collections import deque
from dataclasses import dataclass, field
from typing import Any


@dataclass
class CompiledGraphPlan:
    ordered_node_ids: list[str] = field(default_factory=list)
    node_map: dict[str, dict[str, Any]] = field(default_factory=dict)
    adjacency: dict[str, list[str]] = field(default_factory=dict)
    use_rag: bool = True
    rag_node_ids: list[str] = field(default_factory=list)
    hook_node_ids: list[str] = field(default_factory=list)
    skill_node_ids: list[str] = field(default_factory=list)
    llm_node_ids: list[str] = field(default_factory=list)
    tool_node_ids: list[str] = field(default_factory=list)
    mcp_node_ids: list[str] = field(default_factory=list)
    router_node_ids: list[str] = field(default_factory=list)
    loop_node_ids: list[str] = field(default_factory=list)
    loop_overrides: dict[str, Any] = field(default_factory=dict)
    branches: list[dict[str, Any]] = field(default_factory=list)

    def node_ids_for_kind(self, kind: str) -> list[str]:
        norm = kind.lower().strip()
        if norm in ("rag", "rag_retrieve", "knowledge"):
            return self.rag_node_ids
        if norm in ("hook", "guard", "policy"):
            return self.hook_node_ids
        if norm in ("skill", "skill_load"):
            return self.skill_node_ids
        if norm in ("llm", "llm_call", "agent", "model"):
            return self.llm_node_ids
        if norm in ("tool", "tool_call"):
            return self.tool_node_ids
        if norm in ("mcp", "mcp_tool"):
            return self.mcp_node_ids
        if norm in ("router", "route", "branch"):
            return self.router_node_ids
        if norm in ("loop", "loop_guard"):
            return self.loop_node_ids
        return []

    def summary(self) -> dict[str, Any]:
        return {
            "total_nodes": len(self.node_map),
            "ordered_node_ids": self.ordered_node_ids,
            "use_rag": self.use_rag,
            "branches": self.branches,
            "loop_overrides": self.loop_overrides,
        }


def compile_graph_json(raw_graph: str | dict[str, Any] | None) -> CompiledGraphPlan:
    """Parse visual builder graph JSON into a deterministic execution plan."""
    plan = CompiledGraphPlan()
    if not raw_graph:
        return plan

    try:
        data = json.loads(raw_graph) if isinstance(raw_graph, str) else raw_graph
    except (json.JSONDecodeError, TypeError):
        return plan

    if not isinstance(data, dict):
        return plan

    nodes = data.get("nodes") or []
    edges = data.get("edges") or []
    if not isinstance(nodes, list) or not nodes:
        return plan

    in_degree: dict[str, int] = {}
    for node in nodes:
        if not isinstance(node, dict):
            continue
        nid = str(node.get("id") or "").strip()
        if not nid:
            continue
        plan.node_map[nid] = node
        plan.adjacency[nid] = []
        in_degree[nid] = 0

    for edge in edges:
        if not isinstance(edge, dict):
            continue
        src = str(edge.get("source") or edge.get("from") or "").strip()
        dst = str(edge.get("target") or edge.get("to") or "").strip()
        if src in plan.node_map and dst in plan.node_map:
            plan.adjacency[src].append(dst)
            in_degree[dst] = in_degree.get(dst, 0) + 1
            if edge.get("condition") or edge.get("label"):
                plan.branches.append(
                    {
                        "from": src,
                        "to": dst,
                        "condition": str(edge.get("condition") or edge.get("label")),
                    }
                )

    # Topological BFS traversal from roots
    queue = deque([nid for nid, deg in in_degree.items() if deg == 0])
    visited: set[str] = set()
    while queue:
        nid = queue.popleft()
        if nid in visited:
            continue
        visited.add(nid)
        plan.ordered_node_ids.append(nid)
        for nxt in plan.adjacency.get(nid, []):
            if nxt not in visited:
                queue.append(nxt)

    for nid in plan.node_map:
        if nid not in visited:
            plan.ordered_node_ids.append(nid)

    saw_any_rag_flag = False
    for nid in plan.ordered_node_ids:
        node = plan.node_map[nid]
        ntype = str(node.get("type") or node.get("kind") or "").lower().strip()
        label = str(node.get("label") or "").lower()
        cfg = node.get("config") if isinstance(node.get("config"), dict) else {}

        if ntype in ("rag", "knowledge", "retriever") or "rag" in label:
            saw_any_rag_flag = True
            plan.rag_node_ids.append(nid)
        elif ntype in ("hook", "guard", "policy") or "hook" in label:
            plan.hook_node_ids.append(nid)
        elif ntype in ("skill", "skills") or "skill" in label:
            plan.skill_node_ids.append(nid)
        elif ntype in ("llm", "agent", "model", "reason") or "model" in label or "llm" in label:
            plan.llm_node_ids.append(nid)
        elif ntype in ("mcp",) or "mcp" in label:
            plan.mcp_node_ids.append(nid)
        elif ntype in ("tool", "sandbox") or "tool" in label:
            plan.tool_node_ids.append(nid)
        elif ntype in ("router", "route", "branch") or "route" in label:
            plan.router_node_ids.append(nid)
        elif ntype in ("loop", "guardrail", "loop_guard") or "loop" in label:
            plan.loop_node_ids.append(nid)
            for key in ("max_iterations", "max_tool_calls", "max_wall_time_s", "doom_loop_threshold", "loop_mode"):
                if key in cfg and cfg[key] is not None:
                    plan.loop_overrides[key] = cfg[key]

    # Only disable RAG if graph explicitly defines nodes and omits any RAG node
    if plan.node_map and not saw_any_rag_flag and len(plan.llm_node_ids) > 0:
        plan.use_rag = False

    return plan
