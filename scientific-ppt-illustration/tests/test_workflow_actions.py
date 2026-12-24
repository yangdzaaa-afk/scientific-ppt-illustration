# SPDX-License-Identifier: MIT
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from workflow_actions import ActionRegistry, MissingWorkflowAction, load_registry_module


def plan_with_route(route="local"):
    return {
        "workflow": {
            "schema": "scientific-ppt-workflow-v1",
            "workflow_id": "test-workflow",
            "metadata": {"request": "test"},
            "artifacts": {"request": {"kind": "value", "metadata": {"text": "test"}}},
            "nodes": [
                {"id": "freeze_sources", "action": "freeze_sources", "inputs": ["request"], "outputs": ["source_manifest"]},
                {"id": "resolve_entities", "action": "resolve_entities", "depends_on": ["freeze_sources"], "inputs": ["source_manifest"], "outputs": ["entity_resolution"]},
                {"id": "route", "action": f"route:{route}", "depends_on": ["resolve_entities"], "inputs": ["entity_resolution"], "outputs": ["result"]},
                {"id": "delivery_gate", "action": "delivery_gate", "depends_on": ["route"], "inputs": ["entity_resolution", "result"], "outputs": ["delivery_report"]},
            ],
        }
    }


def test_registry_reports_missing_route_action():
    registry = ActionRegistry(include_route_handoffs=False)
    report = registry.inspect_plan(plan_with_route())
    assert report["missing_actions"] == ["route:local"]
    assert report["execution_ready"] is False
    with pytest.raises(MissingWorkflowAction, match="route:local"):
        registry.bind(plan_with_route())


def test_default_route_handoff_is_registered_but_keeps_host_execution_pending():
    registry = ActionRegistry()
    report = registry.inspect_plan(plan_with_route())
    assert report["missing_actions"] == []
    assert report["default_handoff_actions"] == ["route:local"]
    assert report["execution_ready"] is False
    state = registry.execute(plan_with_route())
    assert state["status"] == "needs_input"
    assert state["completion_claim"] == "direct_script_handoff_only"
    assert all(n["status"] == "pending" for n in state["nodes"])
    assert "delivery_report" not in state["artifacts"]


def test_registered_route_executes_core_and_delivery_actions():
    calls = []

    def route_action(context):
        calls.append(context.node.id)
        return {"result": {"kind": "value", "metadata": {"route": "local", "executed": True}}}

    registry = ActionRegistry()
    registry.register_route("local", route_action, host="test")
    state = registry.execute(plan_with_route())
    assert state["status"] == "succeeded"
    assert calls == ["route"]
    assert state["action_registry"]["execution_ready"] is True
    assert state["artifacts"]["delivery_report"]["metadata"]["status"] == "pending_review"
    assert state["deliverable_ready"] is False
    assert state["completion_claim"] == "requires_output_and_review_evidence"


def test_default_native_route_adapter_executes_guarded_pptx_edit(tmp_path):
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.util import Mm

    source = tmp_path / "source.pptx"
    destination = tmp_path / "edited.pptx"
    presentation = Presentation()
    slide = presentation.slides.add_slide(presentation.slide_layouts[6])
    shape = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Mm(10), Mm(10), Mm(20), Mm(10))
    shape.name = "target"
    shape.fill.solid()
    shape.fill.fore_color.rgb = RGBColor.from_string("123456")
    presentation.save(source)
    plan = plan_with_route("localized_style_edit")
    plan["workflow"]["artifacts"]["source_1"] = str(source)
    plan["workflow"]["nodes"][0]["inputs"].append("source_1")
    route = next(row for row in plan["workflow"]["nodes"] if row["id"] == "route")
    route["inputs"].append("source_manifest")
    route["metadata"] = {
        "route": "localized_style_edit",
        "entry": "scripts/edit_native.py",
        "execution": {
            "source": str(source),
            "destination": str(destination),
            "operations": [{
                "slide": 1,
                "name": "target",
                "style": {"fill_rgb": "A0522D"},
            }],
        },
    }
    state = ActionRegistry().execute(plan)
    assert state["status"] == "succeeded"
    assert state["execution_ready"] is True
    result = state["artifacts"]["result"]["metadata"]
    assert result["status"] == "executed_native"
    assert destination.is_file()
    assert str(Presentation(destination).slides[0].shapes[0].fill.fore_color.rgb) == "A0522D"
    assert state["artifacts"]["result"]["sha256"]
    assert result["host_started"] is False


def test_freeze_action_records_input_source_fingerprints(tmp_path):
    source = tmp_path / "input.csv"
    source.write_text("x,y\n1,2\n", encoding="utf-8")
    plan = plan_with_route()
    plan["workflow"]["artifacts"]["source_1"] = str(source)
    plan["workflow"]["nodes"][0]["inputs"].append("source_1")
    registry = ActionRegistry()
    registry.register_route("local", lambda context: {"result": {"kind": "value"}})
    state = registry.execute(plan)
    metadata = state["artifacts"]["source_manifest"]["metadata"]
    assert metadata["source_paths"] == [str(source.resolve())]
    assert metadata["sources"][0]["sha256"]


def test_resolve_entities_scans_explicit_source_artifacts(tmp_path):
    source = tmp_path / "notes.txt"
    source.write_text("Sample Cu catalyst\n", encoding="utf-8")
    plan = plan_with_route()
    plan["workflow"]["artifacts"]["source_1"] = str(source)
    plan["workflow"]["nodes"][0]["inputs"].append("source_1")
    registry = ActionRegistry()
    registry.register_route("local", lambda context: {"result": {"kind": "value"}})
    state = registry.execute(plan)
    metadata = state["artifacts"]["entity_resolution"]["metadata"]
    assert metadata["status"] == "resolved"
    assert metadata["candidates"][0]["entity"] == "Cu"
    assert metadata["candidates"][0]["sha256"]


def test_delivery_gate_can_publish_hash_guarded_candidates(tmp_path):
    candidate = tmp_path / "candidate.txt"
    destination = tmp_path / "result.txt"
    candidate.write_text("published", encoding="utf-8")
    plan = plan_with_route()
    plan["workflow"]["nodes"][-1].setdefault("metadata", {})["delivery"] = {
        "manifest": str(tmp_path / "delivery.json"),
        "entries": [{"id": "result", "candidate": str(candidate), "destination": str(destination)}],
    }
    registry = ActionRegistry()
    registry.register_route("local", lambda context: {"result": str(candidate)})
    state = registry.execute(plan)
    assert state["status"] == "succeeded"
    assert destination.read_text(encoding="utf-8") == "published"
    assert state["artifacts"]["delivery_report"]["metadata"]["status"] == "published"
    assert state["deliverable_ready"] is True


@pytest.mark.parametrize("case", ["unrelated", "overwrite", "stale"])
def test_delivery_requires_current_output_and_protects_inputs(tmp_path, case):
    source = tmp_path / "source.txt"
    source.write_text("source")
    result = tmp_path / "result.txt"
    result.write_text("result")
    other = tmp_path / "other.txt"
    other.write_text("other")
    dest = source if case == "overwrite" else tmp_path / "final.txt"
    plan = plan_with_route()
    plan["workflow"]["artifacts"]["source"] = str(source)
    plan["workflow"]["nodes"][-1]["metadata"] = {"delivery": {
        "manifest": str(tmp_path / "manifest.json"),
        "entries": [{"candidate": str(other if case == "unrelated" else result), "destination": str(dest)}]}}
    registry = ActionRegistry()
    artifact = {"path": str(result)}
    if case == "stale":
        artifact["sha256"] = "0" * 64
    registry.register_route("local", lambda ctx: {"result": artifact})
    state = registry.execute(plan)
    assert state["status"] == "failed" and not state["deliverable_ready"]
    assert source.read_text() == "source" and not (tmp_path / "final.txt").exists()
    assert not (tmp_path / "manifest.json").exists()


def test_external_registration_module_is_explicitly_loaded(tmp_path):
    module = tmp_path / "actions.py"
    module.write_text(
        "def register(registry):\n"
        "    registry.register_route('local', lambda context: {'result': {'kind': 'value'}})\n",
        encoding="utf-8",
    )
    registry = load_registry_module(ActionRegistry(), module)
    assert registry.inspect_plan(plan_with_route())["execution_ready"] is True


def test_non_strict_execution_records_missing_action_failure():
    state = ActionRegistry(include_route_handoffs=False).execute(plan_with_route(), strict=False)
    assert state["status"] == "failed"
    route = next(row for row in state["nodes"] if row["id"] == "route")
    assert route["status"] == "failed"
    assert "no action registered" in route["error"]
    gate = next(row for row in state["nodes"] if row["id"] == "delivery_gate")
    assert gate["status"] == "blocked"
