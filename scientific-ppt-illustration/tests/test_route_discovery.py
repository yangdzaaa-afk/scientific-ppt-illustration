# SPDX-License-Identifier: MIT
"""Exercise primary route choice, bounded discovery and catalog freshness."""

import json
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import query_capabilities as catalog
import task_router as router


@pytest.mark.parametrize(("text", "expected"), [
    ("别重画参考图，只检查配色", "style_audit"),
    ("先别做组会汇报，只检查 Word 的图号", "manuscript_lint"),
    ("不要重绘，直接插入图片", "image_placement"),
    ("不要插入图片，只改原子颜色", "localized_style_edit"),
    ("别改 ChemDraw，检查 Word 题注", "manuscript_lint"),
    ("不改颜色，只重新排一下面板", "figure_reflow"),
    ("不需要 VESTA，只比较两个 PPT 版本", "document_comparison"),
    ("我只想查一下 SI 的图号，不用改正文", "manuscript_lint"),
    ("帮我查查论文里的图号表号对不对", "manuscript_lint"),
    ("别碰正文和 SI，帮我改一下 Figure 2", "figure_local_revision"),
    ("只改 Figure 2，正文和 SI 不要动", "figure_local_revision"),
    ("把图3换掉，正文、SI和答辩汇报也跟着更新", "paper_linked_revision"),
    ("修改 Figure 3 后同步正文、SI 和汇报", "paper_linked_revision"),
    ("把参考图拆成可编辑 PPT，不要整页图片", "reference_figure_reconstruction"),
    ("不要重新绘制，只调整已有子图的顺序", "figure_reflow"),
    ("用给定的 SMILES 画分子结构", "organic_mechanism"),
    ("不要做文献汇报，只检查导出的 PDF", "publication_pdf_review"),
    ("别重画整张图，只改图里几个原子的颜色", "localized_style_edit"),
    ("帮我把这几张图里的同一样品统一配色", "paper_visual_consistency"),
    ("画个 H 型电解池示意图", "experimental_device_scene"),
    ("画 Nyquist 曲线", "scientific_data_plot"),
    ("帮我用 Origin 画 EIS 曲线", "origin_curve_analysis"),
    ("我想把这批构型放进补充材料", "vesta_batch_si"),
    ("不重绘，只检查论文图注和交叉引用", "manuscript_lint"),
    ("把24个氧原子改为#CC3344，保留O/2不变", "localized_style_edit"),
    ("只检查配色，不要修改 Figure 3", "style_audit"),
    ("不要重画已有图稿，检查 Word 排版", "manuscript_lint"),
    ("不要用 ChemDraw，只重排子图", "figure_reflow"),
])
def test_spoken_request(text, expected):
    result = router.route(text)
    assert result["route"] == expected
    routes = [row["route"] for row in result["suggestions"]]
    assert len(set(routes)) == len(routes)


@pytest.mark.parametrize("text", [
    "不要修改 Figure 3",
    "不需要重排 Figure 3",
    "不要改任何原子颜色",
    "不要用 Origin 画 EIS 曲线",
    "不改变布局，也不要重排子图",
])
def test_forbidden_action_cannot_fall_back_to_an_edit(text):
    result = router.route(text)
    assert result["constraints"]
    assert not result["matched"] and not result["suggestions"]


def test_compute_top_route_once(monkeypatch):
    detect = Mock(wraps=catalog.route_task)
    monkeypatch.setattr(router, "route_task", detect)
    monkeypatch.setattr(catalog, "route_task", detect)
    assert router.route("参考图复刻")["route"] == "reference_figure_reconstruction"
    detect.assert_called_once()


@pytest.mark.parametrize("prompt", ["照附件复刻", "请重建附件参考图", "请把附件中的图重画成可编辑的PPT"])
def test_attachment_reconstruction_and_negation(prompt):
    assert router.route(prompt)["route"] == "reference_figure_reconstruction"
    negative = router.route("不要" + prompt.removeprefix("请") + "，只检查配色")
    assert negative["route"] == "style_audit" and negative["constraints"]
    assert all(row["route"] != "reference_figure_reconstruction" for row in negative["suggestions"])


def test_attachment_alone_does_not_imply_an_image():
    assert router.route("请重建附件中的Word目录")["route"] != "reference_figure_reconstruction"
    assert router.route("不要照着这张图画，只检查配色")["route"] == "style_audit"
    assert router.route("把图重绘成可编辑的PPT")["route"] == "reference_figure_reconstruction"


def test_validate_directory_once_and_recheck_each_call(tmp_path, monkeypatch):
    assets = tmp_path / "assets"
    assets.mkdir()
    paths = ["assets/a.py", "assets/b.py"]
    for relative in paths:
        (tmp_path / relative).touch()
    record = dict(id="C001", implementation_status="partial", validation="not-qualified",
                  implementation=paths, examples=[])
    (assets / "capabilities.json").write_text(json.dumps({"capabilities": [record]}))
    scan = Mock(wraps=catalog.os.scandir)
    with monkeypatch.context() as ctx:
        ctx.setattr(catalog.os, "scandir", scan)
        assert catalog.read_catalog(tmp_path) == [record]
        scan.assert_called_once_with(assets.resolve())
    (tmp_path / paths[0]).unlink()
    with pytest.raises(ValueError, match="out-of-package"):
        catalog.read_catalog(tmp_path)
    (tmp_path / "outside.py").touch()
    with pytest.raises(ValueError, match="out-of-package"):
        catalog._check_reference(assets, "../outside.py", {})


def test_changed_catalog_text_invalidates_search_fragments():
    row = {"name": "硫酸铜样品"}
    assert "硫酸铜" in catalog._discovery_fragments(row)
    row["name"] = "氧化银样品"
    fragments = catalog._discovery_fragments(row)
    assert "硫酸铜" not in fragments and "氧化银" in fragments
