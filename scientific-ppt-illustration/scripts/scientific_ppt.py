# SPDX-License-Identifier: MIT
"""Unified, lightweight entry point for planning a scientific figure task.

This command combines advisory routing and capability discovery in one process.
It does not import Office, Origin, VESTA, RDKit or optional 3-D backends.  The
returned plan is an aid for the agent and does not prevent using another
existing capability after reviewing the complete catalog.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from cli_runtime import configure_utf8_output
from query_capabilities import _summary, discover, read_catalog
from task_router import route
from workflow_engine import WorkflowEngine


def _normalise_sources(sources) -> list[Path]:
    if sources is None:
        return []
    if isinstance(sources, (str, Path)):
        sources = [sources]
    if not isinstance(sources, (list, tuple)):
        raise ValueError("sources must be a path or a list of paths")
    paths = []
    seen = set()
    for raw in sources:
        path = Path(raw).expanduser().resolve(strict=True)
        if not path.is_file():
            raise ValueError(f"source must be a file: {path}")
        if path not in seen:
            paths.append(path)
            seen.add(path)
    return paths


def _workflow_plan(request: str, routed: dict, sources=(), entity_labels=(), entity_aliases=None) -> dict:
    """Build a declarative, resumable plan from an advisory route.

    The unified entry remains side-effect free.  This plan records the data
    hand-offs that an executor must perform and keeps route selection separate
    from completion.  Host-specific actions are intentionally unregistered
    here, so a plan cannot accidentally claim that PowerPoint, Origin, VESTA
    or Word work has already run.
    """
    suggestions = []
    for row in routed.get("suggestions", []):
        if isinstance(row, dict) and row.get("route"):
            suggestions.append(row)
    if not suggestions and routed.get("route"):
        suggestions = [routed]
    unique = []
    seen = set()
    for row in suggestions:
        route_id = str(row["route"])
        if route_id not in seen:
            unique.append(row)
            seen.add(route_id)

    source_paths = list(sources)
    source_ids = [f"source_{index + 1}" for index in range(len(source_paths))]
    nodes = [
        {
            "id": "freeze_sources",
            "action": "freeze_sources",
            "inputs": ["request", *source_ids],
            "outputs": ["source_manifest"],
            "metadata": {
                "purpose": "capture source paths, hashes and edit scope",
                "source_ids": source_ids,
            },
        },
        {
            "id": "resolve_entities",
            "action": "resolve_entities",
            "depends_on": ["freeze_sources"],
            "inputs": ["source_manifest"],
            "outputs": ["entity_resolution"],
            "metadata": {
                "purpose": "resolve unique aliases and preserve review/pending conflicts",
                "conservative": True,
                "labels": list(entity_labels),
                "aliases": entity_aliases,
            },
        },
    ]
    route_nodes = []
    for index, row in enumerate(unique):
        route_id = str(row["route"])
        from route_support import assess_route

        route_detail = assess_route(dict(row), request)
        node_id = f"route_{index + 1}_{route_id}"
        route_nodes.append(node_id)
        nodes.append({
            "id": node_id,
            "action": f"route:{route_id}",
            "depends_on": ["resolve_entities"],
            "inputs": ["source_manifest", "entity_resolution"],
            "outputs": [f"result_{index + 1}"],
            "metadata": {
                "route": route_id,
                "entry": row.get("primary") or row.get("entry"),
                "capability_ids": list(row.get("capability_ids", [])),
                "required_mode": row.get("required_mode"),
                "verification": row.get("verification"),
                "support": route_detail.get("support", {}),
            },
        })
    nodes.append({
        "id": "delivery_gate",
        "action": "delivery_gate",
        "depends_on": route_nodes or ["resolve_entities"],
        "inputs": ["entity_resolution", *[f"result_{i + 1}" for i in range(len(route_nodes))]],
        "outputs": ["delivery_report"],
        "metadata": {
            "purpose": "report per-file success, review, pending and failure states",
            "completion_claim": "requires_executor_and_verification",
        },
    })
    engine = WorkflowEngine(
        nodes,
        artifacts={
            "request": {"kind": "value", "metadata": {"text": request}},
            **{source_id: path for source_id, path in zip(source_ids, source_paths)},
        },
        metadata={
            "request": request,
            "route": routed.get("route"),
            "source_paths": [str(path) for path in source_paths],
            "source_count": len(source_paths),
            "advisory": True,
            "execution_ready": False,
            "host_actions_registered": False,
        },
    )
    snapshot = engine.snapshot()
    snapshot["plan_only"] = True
    snapshot["execution_ready"] = False
    snapshot["registered_actions"] = []
    return snapshot


def execute_plan(plan: dict, *, registry=None, strict: bool = True,
                 retry_failed: bool = False, require_host_actions: bool = False) -> dict:
    """Execute a plan through registered actions or safe direct-entry handoffs.

    The default registry records the selected script, missing task inputs and
    host boundary without starting desktop software.  A caller that needs real
    file edits registers the route callable explicitly.  ``require_host_actions``
    keeps a hard gate for batch jobs that must refuse handoff-only execution.
    """
    from workflow_actions import ActionRegistry, MissingWorkflowAction

    if not isinstance(plan, dict):
        raise ValueError("plan must be an object returned by plan_request")
    active = registry if registry is not None else ActionRegistry()
    if not isinstance(active, ActionRegistry):
        raise TypeError("registry must be an ActionRegistry")
    if require_host_actions:
        report = active.inspect_plan(plan)
        if report["default_handoff_actions"]:
            raise MissingWorkflowAction(
                "Explicit route actions required: "
                + ", ".join(report["default_handoff_actions"])
            )
    return active.execute(plan, strict=strict, retry_failed=retry_failed)


def plan_request(request: str, *, limit: int = 8, sources=None,
                 entity_labels=None, entity_aliases=None) -> dict:
    if not isinstance(request, str) or not request.strip():
        raise ValueError("request must be nonempty text")
    if type(limit) is not int or limit < 1:
        raise ValueError("limit must be positive")
    source_paths = _normalise_sources(sources)
    labels = [str(item).strip() for item in (entity_labels or []) if str(item).strip()]
    if entity_aliases is not None and not isinstance(entity_aliases, dict):
        raise ValueError("entity_aliases must be an object mapping IDs to aliases")
    routed = route(request)
    # task_router already performs the validated catalog lookup and returns
    # bounded matches. Reuse them to avoid a second discovery pass in the
    # unified entry. If a custom router result omits matches, fall back to the
    # direct catalog query.
    matches = routed.get("matches")
    if (not isinstance(matches, list) or
            not any(isinstance(row, dict) and "matched_terms" in row for row in matches)):
        records = read_catalog()
        matches = discover(records, request)
    capabilities = [_summary(row, request.casefold().split()) for row in matches[:limit]]
    return {
        "schema": "scientific-ppt-task-plan-v1",
        "request": request,
        "advisory": True,
        "route": routed,
        "capabilities": capabilities,
        "sources": [str(path) for path in source_paths],
        "entity_labels": labels,
        "workflow": _workflow_plan(request, routed, source_paths, labels, entity_aliases),
        "executor": {
            "module": "scripts.workflow_actions",
            "class": "ActionRegistry",
            "strict_default": True,
            "host_startup": "explicitly registered actions only",
        },
        "instruction": "Review all relevant capabilities and combine existing workflows before writing custom code.",
    }


def main(argv=None):
    configure_utf8_output()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--request", required=True)
    parser.add_argument("--limit", type=int, default=8)
    parser.add_argument("--source", action="append", default=[], help="source file to freeze in the workflow plan")
    parser.add_argument("--entity-label", action="append", default=[], help="label to resolve during source scanning")
    parser.add_argument("--entity-aliases", type=Path, help="JSON mapping of entity IDs to aliases")
    args = parser.parse_args(argv)
    aliases = None
    if args.entity_aliases:
        aliases = json.loads(args.entity_aliases.read_text(encoding="utf-8-sig"))
    print(json.dumps(plan_request(
        args.request,
        limit=args.limit,
        sources=args.source,
        entity_labels=args.entity_label,
        entity_aliases=aliases,
    ), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
