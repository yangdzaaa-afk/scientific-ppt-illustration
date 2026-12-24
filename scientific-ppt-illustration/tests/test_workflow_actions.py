# SPDX-License-Identifier: MIT
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from workflow_actions import ActionRegistry, MissingWorkflowAction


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
    report = ActionRegistry().inspect_plan(plan_with_route())
    assert report["missing_actions"] == ["route:local"]
    assert report["execution_ready"] is False
    with pytest.raises(MissingWorkflowAction, match="route:local"):
        ActionRegistry().bind(plan_with_route())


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


def test_non_strict_execution_records_missing_action_failure():
    state = ActionRegistry().execute(plan_with_route(), strict=False)
    assert state["status"] == "failed"
    route = next(row for row in state["nodes"] if row["id"] == "route")
    assert route["status"] == "failed"
    assert "no action registered" in route["error"]
    gate = next(row for row in state["nodes"] if row["id"] == "delivery_gate")
    assert gate["status"] == "blocked"
