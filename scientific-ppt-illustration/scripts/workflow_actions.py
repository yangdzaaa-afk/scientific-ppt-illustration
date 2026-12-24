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
import os
import re
from tempfile import TemporaryDirectory
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Mapping

from workflow_engine import Artifact, NodeContext, WorkflowEngine


Action = Callable[[NodeContext], Any]
_PATCH = {"localized_style_edit", "figure_local_revision", "figure_reflow"}
_ORIGIN = {"scientific_data_plot", "origin_curve_analysis"}
_HOST_BUILDS = _ORIGIN | {"vesta_batch_si", "paper_linked_revision", "research_talk"}
_ORGANIC = {"organic_mechanism", "organic_synthesis_route"}
_READ_ONLY = {"document_comparison", "publication_pdf_review", "style_audit",
              "manuscript_lint", "entity_provenance", "review_response_mapping"}


def _missing_parameters(action, execution):
    route = action.removeprefix("route:")
    fields = {
        "paper_linked_revision": ("source", "changes", "destination", "allow_host"),
        "document_comparison": ("source", "revised"),
        "graphical_abstract": ("source", "destination"),
        "native_scene": ("source", "destination"),
        "style_audit": ("source",),
        "publication_pdf_review": ("source",),
        "manuscript_lint": ("source",),
        "entity_provenance": ("source",),
        "review_response_mapping": ("source", "revised", "request"),
        "word_document_revision": ("source", "changes", "destination"),
        "scientific_text_formatting": ("source", "changes", "destination"),
        "reference_figure_reconstruction": ("source", "destination"),
        "experimental_device_scene": ("source", "destination"),
        "path_text_edit": ("source", "destination"),
        "paper_visual_consistency": ("source", "destination"),
        "rendered_3d_scene": ("source", "destination"),
    }.get(route)
    if route == "vesta_batch_si":
        fields = ("source", "destination")
    elif route in _HOST_BUILDS and fields is None:
        fields = ("source", "destination", "allow_host")
    if route in _ORGANIC or route in {"field_panels", "microscopy"}:
        fields = ("source", "destination")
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
    skipped = context.node.metadata.get("skip_scan") is True
    if paths and not skipped:
        from entity_source_scanner import scan_sources

        scan = scan_sources(paths, aliases=aliases, labels=labels, include_pending=bool(labels))
    candidates = (scan or {}).get("candidates", [])
    requires_review = any(row.get("status") in {"ambiguous", "pending"} for row in candidates)
    return {"entity_resolution": _value_artifact(
        "entity_resolution",
        {
            "status": "not_requested" if skipped else (
                "review_required" if requires_review else ("resolved" if candidates else "pending")),
            "source_manifest": source_metadata,
            "source_scan": scan,
            "candidates": candidates,
            "automatic_confirmation": False,
            "review_required": not skipped and (requires_review or not candidates),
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
        outputs = {Path(a.path).resolve(): a for a in context.inputs.values()
                   if a.producer and a.path and a.sha256}
        sources = {Path(a.path).resolve() for a in context.artifacts.values()
                   if a.path and not a.producer}
        checked = []
        for row in entries:
            candidate = Path(row["candidate"]).expanduser().resolve(strict=True)
            target = Path(row["destination"]).expanduser().resolve()
            if candidate in sources or target in sources:
                raise ValueError("delivery must preserve frozen sources")
            artifact = outputs.get(candidate)
            if artifact is None:
                raise ValueError("delivery candidate must be an upstream file result")
            if artifact.metadata.get("bundle") or artifact.metadata.get("review_required"):
                raise ValueError("review the full bundle before publishing")
            checked.append(dict(row, expected_sha256=artifact.sha256))
        transaction = DeliveryTransaction.prepare(
            checked,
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
    elif route == "entity_provenance":
        from entity_source_scanner import scan_sources

        report = scan_sources(list(frozen))
        report["automatic_confirmation"] = False
    elif route == "research_talk":
        from research_talk import build

        destination = Path(args["destination"])
        report = build(source, destination)
        target = destination / "talk.pptx"
    elif route == "word_document_revision":
        from manuscript_objects import apply

        target = Path(args["destination"])
        report = apply(source, json.loads(source_path("changes").read_text("utf-8-sig")), target)
    elif route == "scientific_text_formatting":
        from manuscript_objects import apply

        target = Path(args["destination"])
        report = apply(source, json.loads(source_path("changes").read_text("utf-8-sig")), target)
    elif route == "manuscript_lint":
        from manuscript_lint import lint

        report = lint(source, spec=source_path("spec") if args.get("spec") else None)
    elif route == "review_response_mapping":
        from manuscript_objects import responses

        report = responses(
            source, source_path("revised"),
            json.loads(source_path("request").read_text("utf-8-sig")),
        )
    elif route == "paper_linked_revision":
        from paper_series import step

        destination = Path(args["destination"])
        request = manifest.metadata["request_text"].casefold()
        documents = json.loads(source.read_text("utf-8-sig"))["documents"]
        roles = {d.get("role", "talk" if name.lower().endswith(".pptx") else "main")
                 for name, d in documents.items() if d.keys() & {"links", "image", "origin"}}
        required = {role for role, cue in {
            "si": r"(?<![a-z0-9])si(?![a-z0-9])|supporting information|补充材料",
            "talk": r"汇报|(?<![a-z])talk(?![a-z])", "main": "正文",
        }.items() if re.search(cue, request)}
        if required - roles:
            raise ValueError("Missing linked document roles: " + ", ".join(sorted(required - roles)))
        report = step(source, source_path("changes"), destination)
        target = destination / "series.json"
    elif route in {"field_panels", "microscopy"}:
        if route == "field_panels":
            from visual_fields import run
        else:
            from visual_micro import run
        destination = Path(args["destination"])
        run(source, destination)
        target = destination / ("fields.json" if route == "field_panels" else "measurements.json")
        report = {"files": sorted(p.name for p in destination.iterdir()), "visual_validation": "not_run"}
    elif route == "vesta_batch_si":
        from vesta_si import build

        destination = Path(args["destination"])
        renderer = args.get("renderer", "direct")
        if renderer != "direct" and args.get("allow_host") is not True:
            raise ValueError("PowerPoint-backed VESTA output requires allow_host=true")
        report = build(source, destination, renderer=renderer)
        target = destination / "SI_Figures.pptx"
    elif route in _ORIGIN:
        target = _origin_build(source, Path(args["destination"]).absolute())
        report = {"edit_writeback": "not tested", "visual_validation": "not_run"}
    elif route in _ORGANIC:
        from organic_synthesis import build
        from check_chemdraw import inspect_presentation

        target = Path(args["destination"])
        spec = json.loads(source.read_text("utf-8-sig"))
        if target.suffix.lower() != ".pptx" or target.exists() or target.is_symlink():
            raise ValueError("supply a new PPTX output")
        target.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=target.parent) as tmp:
            candidate = Path(tmp) / "chemistry.pptx"
            report = build(spec, candidate, root=source.parent)
            report["drawings"] = inspect_presentation(candidate)
            os.link(candidate, target)
    elif route == "graphical_abstract":
        from graphical_abstract import build

        target = Path(args["destination"])
        report = build(source, target)
    elif route == "native_scene":
        from visual_scenes import run

        target = run(source, Path(args["destination"]))
        report = {"visual_validation": "not_run"}
    elif route == "experimental_device_scene":
        from visual_scenes import run

        target = run(source, Path(args["destination"]))
        report = {"visual_validation": "not_run", "scene_kind": "experimental_device"}
    elif route == "reference_figure_reconstruction":
        from figure_reconstruction import reconstruct

        destination = Path(args["destination"])
        report = reconstruct(source, destination)
        target = destination / "reconstruction.json"
    elif route == "path_text_edit":
        from path_text import build

        target = Path(args["destination"])
        report = build(source, target)
    elif route == "paper_visual_consistency":
        from semantic_palette import plan_semantic_palette

        destination = Path(args["destination"])
        spec = json.loads(source.read_text("utf-8-sig"))
        result = plan_semantic_palette(spec)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        target = destination
        report = {"palette": result, "exported": False,
                  "review_required": bool(result.get("warnings"))}
    elif route == "rendered_3d_scene":
        from rendered_scientific_3d import render_scientific_3d_png

        destination = Path(args["destination"])
        spec = json.loads(source.read_text("utf-8-sig"))
        if isinstance(spec, list):
            layers, options = spec, {}
        elif isinstance(spec, dict):
            layers, options = spec.get("layers"), {k: spec[k] for k in
                ("width", "height", "background", "transparent", "max_faces", "camera", "lighting")
                if k in spec}
        else:
            raise ValueError("3-D scene source must be a layer list or object")
        report = render_scientific_3d_png(layers, destination, **options)
        target = destination
    elif route == "document_comparison":
        revised = source_path("revised")
        if source.suffix.lower() not in {".docx", ".pptx"} or source.suffix.lower() != revised.suffix.lower():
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
    if route == "entity_provenance":
        metadata.update(review_required=True, completion_claim="entity_candidates_only")
    if route not in _HOST_BUILDS:
        metadata["host_started"] = False
    elif target.suffix.lower() != ".opju":
        metadata["bundle"] = True
    if isinstance(report, dict) and (report.get("review") or report.get("pending") or
                                     report.get("findings") or report.get("review_required")):
        metadata["review_required"] = True
    if target is None:
        return {output_id: _value_artifact(output_id, metadata)}
    if not target.is_file() or not target.stat().st_size:
        raise ValueError("expected nonempty candidate file was not produced")
    metadata.update(output=str(target.resolve()), status="executed_native",
                    completion_claim="candidate_written_review_pending")
    if route in {"field_panels", "microscopy"}:
        metadata.update(bundle=True, status="prepared", completion_claim="panel_preparation_only")
    return {output_id: Artifact(output_id, path=str(target.resolve()), metadata=metadata)}


def _origin_build(source, destination):
    """Keep a failed desktop build out of the requested output path."""
    from origin_figures import build

    if destination.exists() or destination.is_symlink():
        raise FileExistsError(destination)
    if destination.suffix.lower() == ".opju":
        build(source, destination)
        return destination
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=destination.parent) as tmp:
        stage = Path(tmp) / "figures"
        build(source, stage)
        index = stage / "index.json"
        data = json.loads(index.read_text("utf-8-sig"))
        data["source_base"] = (os.path.relpath(source.parent, destination)
                               if source.drive == destination.drive else str(source.parent))
        index.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        if not (stage / "figures.pptx").is_file() or not (stage / "figures.pptx").stat().st_size:
            raise RuntimeError("Origin build did not produce figures.pptx")
        if destination.exists() or destination.is_symlink():
            raise FileExistsError(destination)
        stage.rename(destination)
    return destination / "figures.pptx"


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
