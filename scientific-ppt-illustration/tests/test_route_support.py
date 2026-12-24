# SPDX-License-Identifier: MIT
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from route_support import assess_route
from task_router import route


def test_route_contains_honest_support_boundary_for_origin():
    result = route("用我的 Nyquist 数据绘制 EIS 图")
    support = result["support"]
    assert result["route"] == "origin_curve_analysis"
    assert support["implementation_status"] == "partial"
    assert "Origin desktop" in support["host_boundary"]
    assert "column mapping" in support["missing_inputs"]
    assert support["completion_claim"] == "route_selected_only"


def test_composite_request_reports_multiple_domains_and_composition():
    result = route("修改 PPT 图稿并同步正文、SI 和汇报")
    support = result["support"]
    assert support["composition_required"] is True
    assert "ppt_edit" in support["detected_domains"]
    assert "document_link" in support["detected_domains"]
    assert support["next_steps"]


def test_unmatched_request_still_has_a_support_report():
    result = route("帮我处理一个没有说明类型的科研文件")
    assert result["route"] == "scientific_ppt_illustration"
    assert result["support"]["implementation_status"] == "advisory"
    assert result["support"]["missing_inputs"]


def test_assess_route_does_not_claim_execution():
    result = assess_route({"route": "vesta_batch_si", "suggestions": []}, "批量构型排入 SI")
    assert result["support"]["advisory"] is True
    assert result["support"]["completion_claim"] == "route_selected_only"

