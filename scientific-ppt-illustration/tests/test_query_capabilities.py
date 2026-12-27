# SPDX-License-Identifier: MIT
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from query_capabilities import read_catalog, query

def test_entity_aliases_expand_capability_search():
    rows = read_catalog()
    result = query(rows, text="铜银配色")
    assert result
    assert any(row["id"] in {"C017", "C123"} for row in result)

def test_compound_route_reports_entities_and_workflow_hints():
    rows = read_catalog()
    result = query(rows, text="用 Origin 对 CO₂ 做 XPS 分峰并同步 PPT",)
    assert result
    assert any("co₂" in row.get("matched_entities", []) for row in result)
    assert any("origin-analysis" in row.get("route_hints", []) for row in result)


def test_scientific_workflows_return_an_executable_route():
    import ast
    from task_router import route

    root = Path(__file__).resolve().parents[1]
    requests = [
        ("换掉右侧面板，再同步正文和 SI", "C118", "paper_series.py"),
        ("只更新 Figure 3b 的结构图", "C118", "paper_series.py"),
        ("样品和对照要放一起，按印刷字号调整", "C124", "edit_native.py"),
        ("align plot frames for paired controls", "C124", "edit_native.py"),
        ("三维构型的真实材质和环境光照", "C113", "rendered_scientific_3d.py:render_scientific_3d_png"),
        ("给扩散路径画出渐隐的尾迹", "C128", "reference_reconstruction.py"),
        ("移动位点时同步关联标签和箭头", "C128", "reference_reconstruction.py"),
        ("评估候选构图并择优", "C128", "reference_reconstruction.py"),
        ("fix overlapping arrows after preview", "C128", "reference_reconstruction.py"),
        ("HAT 夺氢机理", "C069", "organic_arrows.py:render_mechanism"),
        ("天然产物的多步全合成路线", "C069", "organic_routes.py:render_routes"),
        ("帮我画个 Tafel 图", "C017", "origin_figures.py"),
    ]
    for request, identity, entry in requests:
        match = route(request)["matches"][0]
        assert match["id"] == identity, request
        assert match["entry"] == "scripts/" + entry
        path, _, fn = match["entry"].partition(":")
        assert (root / path).is_file() and (root / match["doc"]).is_file()
        if fn:
            assert fn in {node.name for node in ast.parse((root/path).read_text("utf8")).body
                          if isinstance(node, ast.FunctionDef)}
    assert route("CO₂")["matches"][0]["id"] == "C125"
    assert route("CO₂ 球棍模型")["matches"][0]["id"] == "C019"
    assert " refresh " in route(requests[6][0])["matches"][0]["command"]
    combined=route("用 Origin 修改一条曲线并同步更新论文图稿")["matches"]
    assert [row["id"] for row in combined[:2]] == ["C017","C118"]


def test_cues_do_not_qualify_strict_or_verified_requests():
    rows=read_catalog()
    request="更新局部图版后同步替换正文图片"
    assert not query(rows,text=request,exact=True)
    assert not query(rows,text=request,verified=True)
    assert not query(rows,text=request,category="design")
    assert not query(rows,text="something that is unrelated")

def test_article_figure_request_uses_skill_main_route_and_secondary_workflows():
    from task_router import route

    result = route("重绘文章图标并整理图表")
    assert result["route"] == "reference_figure_reconstruction"
    assert result["entry"] == "scripts/reference_reconstruction.py"
    assert result["forbid_full_slide_picture"] is True
    assert [row["id"] for row in result["matches"][:3]] == ["C128", "C118", "C124"]
    assert result["secondary_routes"] == ["scripts/paper_series.py", "scripts/evidence_layout.py"]


def test_specific_format_and_edit_terms_find_existing_capabilities():
    rows=read_catalog()
    for term,capability in [('XDI','C017'),('scan_window','C017'),('保留原始照片像素','C122'),('组内色阶','C117')]:
        assert query(rows,text=term)[0]['id']==capability
