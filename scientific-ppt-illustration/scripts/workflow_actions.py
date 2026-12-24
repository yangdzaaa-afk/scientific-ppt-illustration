# SPDX-License-Identifier: MIT
"""Explicit action registration for scientific workflow plans.

The route planner only declares actions.  This module is the boundary where a
caller explicitly supplies the Python callables that may run them.  It keeps
host-specific work opt-in and makes missing actions visible before or during a
workflow run.
"""
from __future__ import annotations

import argparse
import importlib
import importlib.util
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Mapping

from workflow_engine import Artifact, NodeContext, WorkflowEngine


Action = Callable[[NodeContext], Any]


class MissingWorkflowAction(KeyError):
    """Raised when strict binding finds a declared action without a callable."""


@dataclass(frozen=True)
class ActionSpec:
    name: str
    action: Action
    routes: tuple[str, ...] = ()
    host: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
    default: bool = False


class ActionRegistry:
    """Map declared action names and routes to explicit Python callables."""

    def __init__(self, *, include_core: bool = True, include_route_handoffs: bool = True):
        self._actions: dict[str, ActionSpec] = {}
        self._include_route_handoffs = include_route_handoffs
        if include_core:
            self.register("freeze_sources", _freeze_sources, metadata={"host": "none"})
            self.register("resolve_entities", _resolve_entities, metadata={"host": "none"})
            self.register("delivery_gate", _delivery_gate, metadata={"host": "review"})

    def register(
        self,
        name: str,
        action: Action,
        *,
        routes: tuple[str, ...] | list[str] = (),
        host: str | None = None,
        metadata: Mapping[str, Any] | None = None,
        replace: bool = False,
        default: bool = False,
    ) -> ActionSpec:
        if not isinstance(name, str) or not name.strip():
            raise ValueError("action name must be nonempty text")
        if not callable(action):
            raise TypeError(f"action {name!r} must be callable")
        key = name.strip()
        if key in self._actions and not replace and not self._actions[key].default:
            raise ValueError(f"action already registered: {key}")
        route_values = tuple(str(item).strip() for item in routes if str(item).strip())
        spec = ActionSpec(key, action, route_values, host, dict(metadata or {}), default)
        self._actions[key] = spec
        for route in route_values:
            route_key = f"route:{route}"
            if (route_key in self._actions and not replace
                    and not self._actions[route_key].default
                    and self._actions[route_key].action is not action):
                raise ValueError(f"route already registered: {route}")
            self._actions[route_key] = spec
        return spec

    def register_route(
        self,
        route: str,
        action: Action,
        *,
        host: str | None = None,
        metadata: Mapping[str, Any] | None = None,
        replace: bool = False,
    ) -> ActionSpec:
        if not isinstance(route, str) or not route.strip():
            raise ValueError("route must be nonempty text")
        return self.register(
            f"route:{route.strip()}",
            action,
            routes=(),
            host=host,
            metadata={"route": route.strip(), **dict(metadata or {})},
            replace=replace,
        )

    def get(self, name: str) -> Action | None:
        spec = self._actions.get(name)
        return spec.action if spec else None

    def spec(self, name: str) -> ActionSpec | None:
        return self._actions.get(name)

    def required_actions(self, plan: Mapping[str, Any]) -> list[str]:
        workflow = plan.get("workflow", plan)
        nodes = workflow.get("nodes", []) if isinstance(workflow, Mapping) else []
        result = []
        seen = set()
        for node in nodes:
            if not isinstance(node, Mapping):
                continue
            action = node.get("action")
            if isinstance(action, str) and action not in seen:
                result.append(action)
                seen.add(action)
        return result

    def _ensure_route_handoffs(self, plan: Mapping[str, Any]) -> None:
        """Register safe direct-entry handoffs for unbound route nodes.

        A handoff records the selected script and its support boundary.  It
        deliberately stops before host execution, so a caller can inspect the
        artifact or replace the default with a real registered action.
        """
        if not self._include_route_handoffs:
            return
        workflow = plan.get("workflow", plan)
        for node in workflow.get("nodes", []) if isinstance(workflow, Mapping) else []:
            action = node.get("action") if isinstance(node, Mapping) else None
            if not isinstance(action, str) or not action.startswith("route:") or action in self._actions:
                continue
            self.register(
                action,
                _route_handoff,
                host="declared-entry",
                metadata={"default_handoff": True},
                default=True,
            )

    def inspect_plan(self, plan: Mapping[str, Any]) -> dict[str, Any]:
        self._ensure_route_handoffs(plan)
        required = self.required_actions(plan)
        registered = [name for name in required if name in self._actions]
        missing = [name for name in required if name not in self._actions]
        workflow = plan.get("workflow", plan)
        pending_defaulted = set()
        if isinstance(workflow, Mapping):
            for node in workflow.get("nodes", []):
                if not isinstance(node, Mapping):
                    continue
                action = node.get("action")
                if action in self._actions and self._actions[action].default:
                    node_metadata = node.get("metadata", {})
                    execution = (node_metadata.get("execution")
                                 if isinstance(node_metadata, Mapping) else None)
                    if not isinstance(execution, Mapping):
                        pending_defaulted.add(action)
        defaulted = [name for name in registered if name in pending_defaulted]
        hosts = sorted({self._actions[name].host for name in registered if self._actions[name].host})
        return {
            "required_actions": required,
            "registered_actions": registered,
            "missing_actions": missing,
            "default_handoff_actions": defaulted,
            "execution_ready": not missing and not defaulted,
            "registered_hosts": hosts,
            "completion_claim": (
                "explicit_callables_registered"
                if not missing and not defaulted
                else "direct_script_handoff_only"
                if not missing
                else "missing_actions"
            ),
        }

    def bind(self, plan: Mapping[str, Any], *, strict: bool = True) -> dict[str, Action]:
        report = self.inspect_plan(plan)
        if strict and report["missing_actions"]:
            raise MissingWorkflowAction(
                "Missing workflow actions: " + ", ".join(report["missing_actions"])
            )
        return {name: self._actions[name].action for name in report["registered_actions"]}

    def execute(
        self,
        plan: Mapping[str, Any],
        *,
        strict: bool = True,
        retry_failed: bool = False,
    ) -> dict[str, Any]:
        """Execute a plan using only explicitly registered callables."""
        workflow = plan.get("workflow", plan)
        if not isinstance(workflow, Mapping):
            raise ValueError("plan must contain a workflow object")
        actions = self.bind(plan, strict=strict)
        engine = WorkflowEngine(
            workflow.get("nodes", []),
            workflow_id=workflow.get("workflow_id"),
            artifacts=workflow.get("artifacts", {}),
            metadata=workflow.get("metadata", {}),
        )
        state = engine.run(actions, retry_failed=retry_failed)
        state["action_registry"] = self.inspect_plan(plan)
        state["plan_only"] = False
        state["execution_ready"] = bool(state["action_registry"]["execution_ready"])
        delivery = state.get("artifacts", {}).get("delivery_report", {})
        delivery_status = (delivery.get("metadata") or {}).get("status")
        state["deliverable_ready"] = delivery_status == "published"
        state["completion_claim"] = (
            "files_published_hash_verified"
            if state["deliverable_ready"]
            else "requires_output_and_review_evidence"
        )
        return state


def _value_artifact(artifact_id: str, metadata: Mapping[str, Any]) -> Artifact:
    return Artifact.from_value(artifact_id, {"kind": "value", "metadata": dict(metadata)})


def _freeze_sources(context: NodeContext) -> dict[str, Artifact]:
    request = context.inputs.get("request")
    text = (request.metadata or {}).get("text") if request else None
    source_rows = []
    for artifact_id, artifact in sorted(context.inputs.items()):
        if artifact_id == "request":
            continue
        source_rows.append({
            "id": artifact_id,
            "path": artifact.path,
            "sha256": artifact.sha256,
            "kind": artifact.kind,
        })
    return {"source_manifest": _value_artifact(
        "source_manifest",
        {
            "frozen": True,
            "request_text": text,
            "source_paths": [row["path"] for row in source_rows if row["path"]],
            "sources": source_rows,
            "requires_input_manifest": not bool(source_rows),
        },
    )}


def _resolve_entities(context: NodeContext) -> dict[str, Artifact]:
    source = context.inputs.get("source_manifest")
    source_metadata = source.metadata if source else {}
    paths = list(source_metadata.get("source_paths") or [])
    labels = list(context.node.metadata.get("labels") or [])
    aliases = context.node.metadata.get("aliases")
    scan = None
    if paths:
        from entity_source_scanner import scan_sources

        scan = scan_sources(paths, aliases=aliases, labels=labels, include_pending=bool(labels))
    candidates = (scan or {}).get("candidates", [])
    requires_review = any(row.get("status") in {"ambiguous", "pending"} for row in candidates)
    return {"entity_resolution": _value_artifact(
        "entity_resolution",
        {
            "status": "review_required" if requires_review else ("resolved" if candidates else "pending"),
            "source_manifest": source_metadata,
            "source_scan": scan,
            "candidates": candidates,
            "automatic_confirmation": False,
            "review_required": requires_review or not candidates,
        },
    )}


def _delivery_gate(context: NodeContext) -> dict[str, Artifact]:
    delivery = context.node.metadata.get("delivery")
    if delivery is not None:
        if not isinstance(delivery, Mapping):
            raise ValueError("delivery metadata must be an object")
        from delivery_protocol import DeliveryTransaction

        entries = delivery.get("entries")
        manifest = delivery.get("manifest")
        if not isinstance(entries, list) or not entries:
            raise ValueError("delivery.entries must be a nonempty list")
        if not isinstance(manifest, (str, Path)):
            raise ValueError("delivery.manifest must be a path")
        transaction = DeliveryTransaction.prepare(
            entries,
            manifest,
            mode=delivery.get("mode", "atomic"),
        )
        report = transaction.publish()
        if report.get("status") != "published":
            raise RuntimeError(
                "delivery transaction failed: " + "; ".join(report.get("errors", []))
            )
        metadata = {
            "status": "published",
            "transaction_manifest": str(Path(manifest).resolve()),
            "entry_count": len(entries),
            "completion_claim": "files_published_hash_verified",
        }
    else:
        metadata = {
            "status": "pending_review",
            "input_artifacts": sorted(context.inputs),
            "host_visual_review": "required_for_host_outputs",
            "completion_claim": "requires_output_and_review_evidence",
        }
    return {"delivery_report": _value_artifact(
        "delivery_report",
        metadata,
    )}


def _route_handoff(context: NodeContext) -> dict[str, Artifact]:
    """Run a safe native adapter when parameters are present, else hand off."""
    output_ids = list(context.node.outputs)
    if len(output_ids) != 1:
        raise ValueError("route handoff requires exactly one declared output")
    support = context.node.metadata.get("support")
    support = support if isinstance(support, Mapping) else {}
    route = context.node.metadata.get("route")
    execution = context.node.metadata.get("execution")
    if route in {"localized_style_edit", "figure_local_revision", "figure_reflow"}:
        if execution is not None and not isinstance(execution, Mapping):
            raise ValueError("route execution metadata must be an object")
        if isinstance(execution, Mapping):
            source = execution.get("source")
            destination = execution.get("destination")
            operations = execution.get("operations")
            if not isinstance(source, (str, Path)) or not isinstance(destination, (str, Path)):
                raise ValueError("native route execution needs source and destination PPTX paths")
            if not isinstance(operations, list) or not operations:
                raise ValueError("native route execution needs a nonempty operations list")
            from edit_native import patch_pptx

            report = patch_pptx(
                source,
                destination,
                operations,
                expected_sha256=execution.get("expected_sha256"),
            )
            return {output_ids[0]: _value_artifact(output_ids[0], {
                "status": "executed_native",
                "route": route,
                "entry": context.node.metadata.get("entry", "scripts/edit_native.py"),
                "output": str(Path(destination).resolve()),
                "report": report,
                "completion_claim": "native_file_written_structurally_checked",
                "host_started": False,
            })}
    metadata = {
        "status": "handoff_pending_host_execution",
        "route": route,
        "entry": context.node.metadata.get("entry"),
        "required_inputs": list(support.get("required_inputs") or []),
        "missing_inputs": list(support.get("missing_inputs") or []),
        "host_boundary": support.get("host_boundary"),
        "execution_boundary": support.get("execution_boundary"),
        "completion_claim": "direct_script_handoff_only",
        "host_started": False,
    }
    return {output_ids[0]: _value_artifact(output_ids[0], metadata)}


def _load_plan(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict):
        raise ValueError("workflow plan must be a JSON object")
    return data


def load_registry_module(registry: ActionRegistry, source: str | Path) -> ActionRegistry:
    """Load an explicit registration module and call its ``register`` hook."""
    if not isinstance(registry, ActionRegistry):
        raise TypeError("registry must be an ActionRegistry")
    if isinstance(source, Path) or (isinstance(source, str) and Path(source).is_file()):
        path = Path(source).expanduser().resolve(strict=True)
        spec = importlib.util.spec_from_file_location(f"scientific_workflow_actions_{path.stem}", path)
        if spec is None or spec.loader is None:
            raise ValueError(f"cannot load action module: {path}")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    else:
        module = importlib.import_module(str(source))
    hook = getattr(module, "register", None)
    if not callable(hook):
        raise ValueError("action module must expose register(registry)")
    result = hook(registry)
    return result if isinstance(result, ActionRegistry) else registry


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("--inspect", action="store_true")
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--actions-module", help="explicit module or .py file exposing register(registry)")
    parser.add_argument("--non-strict", action="store_true", help="record missing actions as failed nodes")
    parser.add_argument("--retry-failed", action="store_true")
    args = parser.parse_args(argv)
    plan = _load_plan(args.plan)
    registry = ActionRegistry()
    if args.actions_module:
        registry = load_registry_module(registry, args.actions_module)
    if args.execute:
        result = registry.execute(
            plan,
            strict=not args.non_strict,
            retry_failed=args.retry_failed,
        )
    else:
        result = registry.inspect_plan(plan)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
