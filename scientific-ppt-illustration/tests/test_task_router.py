# SPDX-License-Identifier: MIT
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from task_router import route


def test_reference_redraw_has_one_primary_route_and_bounded_load_order():
    result = route("重绘文章图标并整理图表，参考附件 PPT")
    assert result["matched"] is True
    assert result["route"] == "reference_figure_reconstruction"
    assert result["primary"] == "scripts/figure_reconstruction.py"
    assert result["forbid_full_slide_picture"] is True
    assert result["load_order"][:3] == [
        "task_router.py", "query_capabilities.py", "scripts/figure_reconstruction.py"
    ]
    assert "references/reference-reproduction.md" in result["documents"]


@pytest.mark.parametrize(
    "text",
    ["按填充模型修改分子颜色", "只改基底颜色，保留三维效果", "统一 CPK 颜色"],
)
def test_local_style_requests_route_to_native_edit(text):
    result = route(text)
    assert result["route"] == "localized_style_edit"
    assert result["primary"] == "scripts/edit_native.py"
    assert result["required_mode"] == "native_or_hybrid"


def test_unknown_request_explicitly_falls_back_to_capability_query():
    result = route("帮我处理一个没有说明类型的科研文件")
    assert result["matched"] is False
    assert "query_capabilities.py" in result["next"]


def test_composite_request_returns_multiple_advisory_workflows():
    result = route("重绘文章图稿并整理图表，同时同步正文和 SI")
    routes = [item["route"] for item in result["suggestions"]]
    assert result["advisory"] is True
    assert routes[:3] == [
        "reference_figure_reconstruction", "paper_linked_revision", "figure_reflow"
    ]
    assert result["route"] == "reference_figure_reconstruction"


def test_negated_condition_is_reported_without_selecting_the_forbidden_route():
    result = route("重新组织图表，但不要改颜色")
    assert result["route"] == "figure_reflow"
    assert "不要改颜色" in result["constraints"]
    assert all(item["route"] != "localized_style_edit" for item in result["suggestions"])


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("只调整三张已有子图的阅读顺序和面板间距，保留手工标签", "figure_reflow"),
        ("将一批吸附构型按位点分组后排入 Supporting Information", "vesta_batch_si"),
        ("让流路标签沿折线保持可编辑，并不要把整页变成图片", "path_text_edit"),
    ],
)
def test_catalog_fallback_routes_unregistered_composite_phrasing(text, expected):
    result = route(text)
    assert result["matched"] is True
    assert result["route"] == expected
    assert result["advisory"] is True
    assert result["capability_ids"]
