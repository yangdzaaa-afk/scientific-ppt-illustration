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
_PATCH = {"localized_style_edit", "figure_local_revision", "figure_reflow", "scientific_text_formatting"}


def _missing_parameters(action, execution):
    route = action.removeprefix("route:")
    fields = {
        "paper_linked_revision": ("source", "changes", "destination", "allow_host"),
        "document_comparison": ("source", "revised"),
        "graphical_abstract": ("source", "destination"),
        "native_scene": ("source", "destination"),
        "style_audit": ("source",),
        "publication_pdf_review": ("source",),
    }.get(route)
    if route in _PATCH:
        fields = ("source", "destination", "operations")
    if fields is None:
        return ["explicit action or direct script required"]
    args = execution if isinstance(execution, Mapping) else {}
    return [key for key in fields if not args.get(key)
            or (key == "allow_host" and args[key] is not True)]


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
        """Bind built-ins lazily. Missing inputs are handled before execution."""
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
        missing_parameters = {}
        if isinstance(workflow, Mapping):
            for node in workflow.get("nodes", []):
                if not isinstance(node, Mapping):
                    continue
                action = node.get("action")
                if action in self._actions and self._actions[action].default:
                    node_metadata = node.get("metadata", {})
                    execution = (node_metadata.get("execution")
                                 if isinstance(node_metadata, Mapping) else None)
                    missing_fields = _missing_parameters(action, execution)
                    if missing_fields:
                        missing_parameters[node["id"]] = missing_fields
                        pending_defaulted.add(action)
        defaulted = [name for name in registered if name in pending_defaulted]
        hosts = sorted({self._actions[name].host for name in registered if self._actions[name].host})
        return {
            "required_actions": required,
            "registered_actions": registered,
            "missing_actions": missing,
            "default_handoff_actions": defaulted,
            "missing_parameters": missing_parameters,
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
        report = self.inspect_plan(plan)
        if report["default_handoff_actions"]:
            # Do not execute a partial set of writes or advance the delivery gate.
            state = engine.snapshot()
            state.update(status="needs_input", plan_only=True, execution_ready=False,
                         deliverable_ready=False, action_registry=report,
                         completion_claim="direct_script_handoff_only")
            return state
        conflicts = engine.validate_artifacts()
        if conflicts:
            raise ValueError("; ".join(conflicts))
        state = engine.run(actions, retry_failed=retry_failed)
        state["action_registry"] = report
        state["plan_only"] = False
        state["execution_ready"] = bool(state["action_registry"]["execution_ready"])
        delivery = state.get("artifacts", {}).get("delivery_report", {})
        delivery_status = (delivery.get("metadata") or {}).get("status")
        state["deliverable_ready"] = state["status"] == "succeeded" and delivery_status == "published"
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
    for artifact_id, artifact in context.inputs.items():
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
    if paths and not context.node.metadata.get("skip_scan"):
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
    """Only dispatch a supported, explicitly parameterized operation."""
    route = context.node.action.removeprefix("route:")
    if _missing_parameters(context.node.action, context.node.metadata.get("execution")):
        raise MissingWorkflowAction(route)
    args = context.node.metadata["execution"]
    if context.node.metadata.get("route", route) != route or len(context.node.outputs) != 1:
        raise ValueError("route metadata and action must agree and declare one output")
    output_id = context.node.outputs[0]
    manifest = context.inputs.get("source_manifest")
    frozen = {Path(row["path"]): row["sha256"] for row in
              (manifest.metadata["sources"] if manifest else []) if row["path"]}

    def source_path(key):
        path = Path(args[key]).resolve(strict=True)
        if path not in frozen or not frozen[path]:
            raise ValueError(f"{key} must be a frozen source")
        return path

    source = source_path("source")
    target = None
    if route in _PATCH:
        from edit_native import patch_pptx

        if args.get("expected_sha256", frozen[source]) != frozen[source]:
            raise ValueError("source SHA256 conflict")
        target = Path(args["destination"])
        report = patch_pptx(source, target, args["operations"], expected_sha256=frozen[source])
    elif route == "paper_linked_revision":
        from paper_series import step

        destination = Path(args["destination"])
        report = step(source, source_path("changes"), destination)
        target = destination / "series.json"
    elif route == "graphical_abstract":
        from graphical_abstract import build

        target = Path(args["destination"])
        report = build(source, target)
    elif route == "native_scene":
        from visual_scenes import run

        target = run(source, Path(args["destination"]))
        report = {"visual_validation": "not_run"}
    elif route == "document_comparison":
        revised = source_path("revised")
        if source.suffix.lower() != revised.suffix.lower():
            raise ValueError("comparison needs two documents of the same type")
        if source.suffix.lower() == ".docx":
            from manuscript_objects import compare
        else:
            from presentation_compare import compare
        report = compare(source, revised)
    elif route == "publication_pdf_review":
        from paper_pdf_review import review

        report = review(source, word=source_path("word") if args.get("word") else None)
    elif route == "style_audit":
        from edit_native import read_inventory
        from figure_styles import template_inventory

        report = {"objects": read_inventory(source), "theme": template_inventory(source),
                  "scope": "PPTX inventory only, no consistency verdict"}
    else:
        raise MissingWorkflowAction(route)
    metadata = {"route": route, "report": report, "status": "inspected",
                "completion_claim": "structural_report_only"}
    if route != "paper_linked_revision":
        metadata["host_started"] = False
    if target is None:
        return {output_id: _value_artifact(output_id, metadata)}
    metadata.update(output=str(target.resolve()), status="executed_native",
                    completion_claim="candidate_written_review_pending")
    return {output_id: Artifact(output_id, path=str(target.resolve()), metadata=metadata)}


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
    if args.execute and result["status"] != "succeeded":
        raise SystemExit(2)


if __name__ == "__main__":
    main()
