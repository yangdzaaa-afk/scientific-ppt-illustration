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
    assert result["primary"] == "scripts/reference_reconstruction.py"
    assert result["forbid_full_slide_picture"] is True
    assert result["load_order"][:3] == [
        "task_router.py", "query_capabilities.py", "scripts/reference_reconstruction.py"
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


def test_composite_document_link_beats_isolated_si_fallback():
    result = route("修改 Figure 3 后同步正文、SI 和汇报")
    assert result["route"] == "paper_linked_revision"
    assert "composite_document_link" in result["matched_triggers"]
    assert result["support"]["composition_required"] is True


def test_negative_document_link_does_not_trigger_linked_revision():
    result = route("修改 Figure 3，但不要同步正文和 SI")
    assert result["route"] != "paper_linked_revision"
    assert "paper_linked_revision" not in [item["route"] for item in result.get("suggestions", [])]


def test_negative_reconstruction_does_not_trigger_reference_rebuild():
    result = route("不要重绘文章图稿，只检查导出的 PDF")
    assert result["route"] == "publication_pdf_review"
    assert result["route"] != "reference_figure_reconstruction"


@pytest.mark.parametrize(("query_text", "expected"), [
    ("把整张图片转成可编辑 PPT", "reference_figure_reconstruction"),
    ("按这张图重画可编辑科研机理图", "reference_figure_reconstruction"),
    ("天然产物多步全合成路线", "organic_synthesis_route"),
    ("化学式设置原生上下标", "scientific_text_formatting"),
    ("画一个电催化 H 型池", "experimental_device_scene"),
    ("在 Word 里整理图表目录", "word_document_revision"),
    ("只检查 SI 的图号，不修改正文", "manuscript_lint"),
    ("检查正文图号，不要修改图片", "manuscript_lint"),
    ("只改图，不动正文和 SI", "figure_local_revision"),
    ("请用输入的数据生成 Nyquist 图", "scientific_data_plot"),
    ("整理数据并计算误差棒", "scientific_data_plot"),
    ("读取 Excel 生成图表，不改原始数据", "scientific_data_plot"),
    ("不要重绘文章图表，只检查配色", "style_audit"),
    ("修改 Figure 3，但不要同步正文和 SI", "figure_local_revision"),
    ("比较两个 PPT 版本的对象变化", "document_comparison"),
    ("将审稿意见映射到论文修改位置", "review_response_mapping"),
])
def test_domain_routes_choose_specific_existing_entry(query_text, expected):
    result = route(query_text)
    assert result["route"] == expected
    assert result["primary"]


def test_entity_identity_requests_use_provenance_entry():
    result = route("正文、图稿和 Origin 中的同一对象身份如何确认")
    assert result["route"] == "entity_provenance"
    assert result["primary"] == "scripts/scientific_entity_graph.py"
    assert result["support"]["completion_claim"] == "route_selected_only"


@pytest.mark.parametrize("text", [
    "把正文、SI 和 PPT 的图稿修改同步起来",
    "更新局部图版并同步替换图",
])
def test_linked_revision_requires_a_task_contract(text):
    result = route(text)
    assert result["route"] == "paper_linked_revision"
    assert result["contract_required"] is True


@pytest.mark.parametrize("text", [
    "统一全文图稿配色和风格",
    "整篇论文视觉统一，所有 Figure 保持样品颜色一致",
    "统一全文图表字体并跨图同步配色",
])
def test_paper_visual_consistency_routes_to_existing_shared_palette_workflow(text):
    result = route(text)
    assert result["route"] == "paper_visual_consistency"
    assert result["primary"] == "scripts/semantic_palette.py"
    assert {"C123", "C125", "C126"}.issubset(result["capability_ids"])


@pytest.mark.parametrize("text", [
    "检查导出的 PDF 字体、矢量图和图片分辨率",
    "Word 导出 PDF 后做印刷质量检查",
])
def test_publication_pdf_review_routes_to_existing_pdf_quality_workflow(text):
    result = route(text)
    assert result["route"] == "publication_pdf_review"
    assert result["primary"] == "scripts/paper_pdf_review.py"
    assert result["contract_required"] is True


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


@pytest.mark.parametrize(("text", "figure", "panel"), [
    ("修改 Figure 1 后同步正文和 SI 的图注和面板引用", "1", ""),
    ("把 Figure 1b 替换成新的谱图，再更新正文与补充材料的图注和交叉引用", "1", "b"),
    ("请先调整图 12 的面板顺序，然后同步主文及补充信息的题注", "12", ""),
    ("把图 3 的面板顺序对调，再更新 SI 和主稿中对应的图注", "3", ""),
    ("交换 Fig. 4 的两个子图，同步正文与补充材料的面板引用。", "4", ""),
    ("先把图 2 替换成高分辨率截面图，并将补充信息与主稿的题注同步更新。", "2", ""),
    ("更换图 7c 为新版形貌图，然后把主文及 SI 的面板引用更新。", "7", "c"),
])
def test_registered_figure_edit_precedes_caption_or_reference_sync(text, figure, panel):
    result = route(text)
    assert result["route"] == "paper_linked_revision"
    assert "linked_figure_caption_edit" in result["matched_triggers"]
    assert result["parameters"]["documents"] == ["main", "si"]
    assert [(t["figure"], t["panel"]) for t in result["parameters"]["targets"]] == [(figure, panel)]


@pytest.mark.parametrize(("text", "expected"), [
    ("修改 Figure 1 后不要同步正文和 SI 的图注和面板引用", "figure_local_revision"),
    ("修改 Figure 1，正文和 SI 的图注是背景，请不要更改文档", "figure_local_revision"),
    ("请在 Word 里修改 Figure 1 的图注样式，然后同步正文和 SI 的图注格式", "word_document_revision"),
    ("修改 Word 正文和 SI 的段落行距并统一排版", "manuscript_format"),
    ("只检查 Word 正文和 SI 的 Figure 1 图注与交叉引用", "manuscript_lint"),
    ("分析原始 XPS 数据并拟合分峰；Figure 1 的图注可以在正文和 SI 找到", "origin_curve_analysis"),
])
def test_document_or_plot_words_do_not_imply_linked_artwork_edit(text, expected):
    assert route(text)["route"] == expected


@pytest.mark.parametrize("text", [
    "只把 Figure 1b 替换成新面板，正文和 SI 的图注都不要动",
    "修改 Figure 1 的图注后同步正文和 SI",
    "修改 Figure 1 后同步正文和 SI 的图注字号和行距",
    "修改 Figure 1 后在正文和 SI 之间同步 Zotero 参考文献",
    "修改 Figure 1 后无需再同步正文和 SI 的图注",
    "只替换 Figure 1b 的图片，不同步正文或 SI 的图注",
    "替换 Figure 1b 为重新分析原始谱线计算的拟合图，再更新正文和 SI 的图注",
])
def test_declined_or_ambiguous_caption_edit_is_not_new_composite(text):
    result = route(text)
    assert "linked_figure_caption_edit" not in result.get("matched_triggers", ())
    assert result["route"] != "paper_linked_revision"

def test_refresh_only_does_not_acquire_permission_to_edit_figure():
    # This was already a linked-document request, *without* a figure edit.
    result = route("不要修改 Figure 1，只同步正文和 SI 的图注")
    assert result["route"] == "paper_linked_revision"
    assert "linked_figure_caption_edit" not in result["matched_triggers"]
    assert result["parameters"]["protected_scope"] == [
        {"text": "不要修改 Figure 1", "rule": "do_not_modify", "applies_to": "target", "target": "Figure 1"}
    ]
