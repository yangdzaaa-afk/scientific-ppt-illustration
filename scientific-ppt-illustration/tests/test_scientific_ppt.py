import sys
from pathlib import Path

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
