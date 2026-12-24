import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from scientific_ppt import plan_request


def test_unified_entry_returns_capabilities_and_composite_route():
    plan = plan_request("重绘文章图稿并整理图表，同时同步正文和 SI", limit=5)
    assert plan["schema"] == "scientific-ppt-task-plan-v1"
    assert plan["route"]["advisory"] is True
    assert plan["route"]["route"] == "reference_figure_reconstruction"
    assert any(item["route"] == "figure_reflow" for item in plan["route"]["suggestions"])
    assert plan["capabilities"]


def test_unified_entry_falls_back_to_catalog_for_unseen_wording():
    plan = plan_request("把已经画好的 PPT 中所有箭头统一成相同线宽", limit=5)
    assert plan["route"]["advisory"] is True
    assert plan["capabilities"]
    assert any(item["id"] == "C117" for item in plan["capabilities"])


def test_unified_entry_discovers_unregistered_natural_language_fragments():
    plan = plan_request("把图中所有箭头线宽统一，其他对象不要动", limit=5)
    assert plan["route"]["matched"] is True
    assert plan["route"]["route"] == "localized_style_edit"
    assert plan["capabilities"][0]["id"] == "C117"
    assert "箭头" in plan["capabilities"][0]["matched_terms"]


def test_unified_entry_emits_declared_resumable_workflow_without_claiming_execution():
    plan = plan_request("修改 Figure 3 后同步正文、SI 和汇报", limit=5)
    workflow = plan["workflow"]
    assert workflow["schema"] == "scientific-ppt-workflow-v1"
    assert workflow["plan_only"] is True
    assert workflow["execution_ready"] is False
    assert workflow["status"] == "pending"
    node_ids = [row["id"] for row in workflow["nodes"]]
    assert node_ids[:2] == ["freeze_sources", "resolve_entities"]
    assert "delivery_gate" in node_ids
    route_nodes = [row for row in workflow["nodes"] if row["id"].startswith("route_")]
    assert route_nodes
    assert route_nodes[0]["metadata"]["support"]["required_inputs"]
    assert all(row["status"] == "pending" for row in workflow["nodes"])


def test_unified_entry_freezes_real_source_artifacts(tmp_path):
    source = tmp_path / "input.csv"
    source.write_text("x,y\n1,2\n", encoding="utf-8")
    plan = plan_request("用给定表格生成曲线", sources=[source], limit=3)
    assert plan["sources"] == [str(source.resolve())]
    workflow = plan["workflow"]
    assert workflow["metadata"]["source_count"] == 1
    freeze = next(row for row in workflow["nodes"] if row["id"] == "freeze_sources")
    assert freeze["inputs"] == ["request", "source_1"]
    assert workflow["artifacts"]["source_1"]["path"] == str(source.resolve())
    assert workflow["artifacts"]["source_1"]["sha256"]


def test_unified_entry_passes_explicit_entity_labels_to_resolver(tmp_path):
    source = tmp_path / "notes.txt"
    source.write_text("Sample-A\n", encoding="utf-8")
    plan = plan_request(
        "确认样品身份",
        sources=[source],
        entity_labels=["Sample-A"],
        entity_aliases={"Cu-1": ["Sample-A"]},
        limit=3,
    )
    resolve = next(row for row in plan["workflow"]["nodes"] if row["id"] == "resolve_entities")
    assert resolve["metadata"]["labels"] == ["Sample-A"]
    assert resolve["metadata"]["aliases"] == {"Cu-1": ["Sample-A"]}


def test_execute_plan_reports_handoff_without_host_action():
    from scientific_ppt import execute_plan

    plan = plan_request("用给定表格生成曲线", limit=3)
    state = execute_plan(plan)
    assert state["status"] == "needs_input"
    assert state["execution_ready"] is False
    assert state["completion_claim"] == "direct_script_handoff_only"


def test_execute_plan_uses_safe_handoff_until_host_action_is_registered():
    from scientific_ppt import execute_plan
    from workflow_actions import MissingWorkflowAction

    plan = plan_request("修改 Figure 3 后同步正文、SI 和汇报", limit=3)
    state = execute_plan(plan)
    assert state["status"] == "needs_input"
    assert state["execution_ready"] is False
    assert "result_1" not in state["artifacts"]
    with pytest.raises(MissingWorkflowAction):
        execute_plan(plan, require_host_actions=True)


def test_scene_cli_and_read_only_comparison(tmp_path, capsys):
    import json
    from pptx import Presentation
    from scientific_ppt import main, run_request
    recipe = Path(__file__).resolve().parents[1] / "assets/site-mechanism-example.json"
    output = tmp_path / "candidate"
    main(["--request", "双位点表面迁移与体相脱附对照机理图", "--execute",
          "--source", str(recipe), "--output", str(output)])
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == "succeeded" and not result["deliverable_ready"]
    first = output / "scenes.pptx"
    assert Path(result["artifacts"]["result_1"]["path"]) == first
    deck = Presentation(first)
    assert len(deck.slides) == 1
    deck.slides[0].shapes[0].name = "revised"
    second = tmp_path / "revised.pptx"
    deck.save(second)
    compared = run_request("比较两个 PPT 版本的对象变化", sources=[first, second])
    assert compared["artifacts"]["result_1"]["metadata"]["report"]["slide_changes"]


def test_unavailable_action_cannot_publish_or_claim_success(tmp_path):
    from scientific_ppt import execute_plan
    plan = plan_request("修改 Figure 3 后同步正文和 SI")
    nodes = plan["workflow"]["nodes"]
    nodes[2]["metadata"]["execution"] = {"source": "untrusted.json"}
    nodes[-1]["metadata"]["delivery"] = {"manifest": str(tmp_path / "delivery.json")}
    state = execute_plan(plan)
    assert state["status"] == "needs_input" and not state["deliverable_ready"]
    assert not list(tmp_path.iterdir())


def test_changed_source_aborts_before_edit(tmp_path):
    from scientific_ppt import execute_plan
    source = tmp_path / "input.pptx"
    source.write_bytes(b"original")
    plan = plan_request("批量改色", sources=[source])
    output = tmp_path / "candidate.pptx"
    plan["workflow"]["nodes"][2]["metadata"]["execution"] = {
        "source": str(source), "destination": str(output), "operations": [{"slide": 1}]}
    source.write_bytes(b"changed")
    with pytest.raises(ValueError, match="artifact changed"):
        execute_plan(plan)
    assert not output.exists()
