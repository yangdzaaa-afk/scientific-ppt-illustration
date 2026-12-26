# SPDX-License-Identifier: MIT
"""Scientific source selection, native inset edits and Origin preservation."""

import sys
from pathlib import Path

import pytest
from pptx import Presentation

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import origin_figures
from edit_native import patch_pptx
from native_connections import connect_shapes
from origin_pie import validate
from pptx_primitives import Canvas
from scientific_ppt import _brief_result, run_request
from task_router import route


@pytest.mark.parametrize(("request_text", "task"), [
    ("正文 Figure 1c 三条竖线上方标注晶面，帮我在 Origin 中进行标记", "peak_labels"),
    ("去掉figure3f的线条下渐变颜色", "plot_fill"),
    ("SI里的XPS的颜色没有与正文配色统一，S35d，S3、4的字体不对", "plot_style"),
    ("帮我移动到下面这个si中Ag的，太靠近中间了", "unspecified_position"),
    ("曲线上被圈出的小圆标记向下移，放大圆位置可以不变", "inset"),
    ("放大 **25508–25518 eV** 区域，尽量包含上升段开始弯曲的位置", "data_window"),
])
def test_source_before_layout_or_sync(request_text, task):
    plan = route(request_text)
    assert plan["route"] == "figure_source_inspection"
    assert plan["matched_triggers"] == [task]
    assert plan["forbid_full_slide_picture"]
    assert len(plan["suggestions"]) == 1


def test_sync_requires_separate_scope():
    prompt = "SI Figure S7 放大圆向下移动"
    assert [r["route"] for r in route(prompt + "，同步更新 Word")["suggestions"]] == [
        "figure_source_inspection", "paper_linked_revision"]
    assert len(route(prompt + "，不要同步正文")["suggestions"]) == 1
    assert route("我手动调整了一些，帮我更新si的word及图注")["route"] == "paper_linked_revision"
    assert route("更新Word文档的图片引用")["route"] == "word_document_revision"
    assert route("只检查 XPS 曲线下的填充颜色")["route"] == "style_audit"


def test_pie_and_inspection_host_boundaries(tmp_path):
    prompt = "看下S1的文件夹我们需要重绘文献调研图表，需要用origin绘制饼状图放到ppt中"
    assert route(prompt)["route"] == "origin_pie"
    assert route("不要用 Origin 绘制饼图，只检查配色")["route"] == "style_audit"
    assert route("按参考图复刻 Origin 饼图")["route"] == "reference_figure_reconstruction"
    recipe = tmp_path / "pie.json"
    recipe.write_text("{}")
    output = tmp_path / "pie.opju"
    state = run_request(prompt, sources=recipe, destination=output)
    assert state["status"] == "needs_input" and not output.exists()
    output.write_bytes(b"untouched")
    state = run_request("XRD标注晶面", sources=output)
    assert state["status"] == "needs_input"
    assert output.read_bytes() == b"untouched"


def test_pie_categories_with_equal_counts_keep_distinct_keys():
    data = {"categories": ["one", "two", "three", "four"], "counts": [20, 12, 12, 6],
            "colors": ["#182F4A", "#E89E19", "#337FB4", "#C4E2F7"], "dimension": "3d"}
    rows = validate(data, "不要平面，用立体")
    assert [r["percent"] for r in rows] == [40, 24, 24, 12]
    assert rows[1]["key"] != rows[2]["key"]
    for wrong in ({"counts": [1, 2]}, {"counts": [0, 2, 3, 4]}, {"counts": [True, 2, 3, 4]},
                  {"categories": ["one", "one", "two", "three"]}, {"colors": ["#001122"] * 4},
                  {"dimension": "2d"}):
        with pytest.raises(ValueError):
            validate(data | wrong, "立体饼图")


def marker_deck(path):
    canvas = Canvas()
    marker = canvas.ellipse("ring", 120, 125, 36, 36, "337FB4")
    window = canvas.ellipse("detail", 420, 100, 160, 160, "C4E2F7")
    connect_shapes(canvas, "leader", marker, window, source_site=6, target_site=2)
    canvas.save(path)


def test_move_marker_preserves_window_and_repairs_leader(tmp_path):
    src, dst = tmp_path / "orig.pptx", tmp_path / "modified.pptx"
    marker_deck(src)
    source = src.read_bytes()
    state = run_request("放大圆不动，取样圈下移", sources=src)
    meta = _brief_result(state)["result"]["metadata"]
    assert meta["completion_claim"] == "source_inventory_only"
    assert not state["deliverable_ready"] and not meta["host_started"]
    assert meta["report"]["slides"][0]["ellipses"] == ["ring", "detail"]
    move = {"marker": {"name": "ring"}, "window": {"name": "detail"}, "delta_mm": [0, 2]}
    for invalid in (dict(move, marker=move["window"]), dict(move, marker=move["window"], window=move["marker"]),
                    dict(move, marker={"name": "leader"}), dict(move, delta_mm=[0, 0])):
        with pytest.raises(ValueError):
            patch_pptx(src, dst, [{"slide": 1, "move_inset_marker": invalid}])
        assert not dst.exists()
    report = patch_pptx(src, dst, [{"slide": 1, "move_inset_marker": move}],
                        expected_sha256=meta["report"]["source_sha256"])
    assert report["changes"][0]["connectors"][0]["name"] == "leader"
    a, b = (Presentation(file).slides[0].shapes for file in (src, dst))
    assert b[0].top == a[0].top + 72000 and b[0].left == a[0].left
    assert b[1]._element.xml == a[1]._element.xml
    assert b[2].begin_y == a[2].begin_y + 72000 and b[2].end_y == a[2].end_y
    assert src.read_bytes() == source


def test_origin_preservation_rejects_flattening_and_stale_preview(monkeypatch):
    monkeypatch.setattr(origin_figures, "scan", lambda rows: rows)
    item = {"contents_sha256": "a", "emf_sha256": "b", "ole_sha256": "c", "progId": "Origin", "box_mm": [1, 2, 3, 4]}
    src = {"1/chart": item, "1/other": item}
    origin_figures.compare(src, src, preserve=True)
    for changed in ({}, {"1/other": item}, dict(src, extra=item),
                    {"1/chart": dict(item, contents_sha256="d"), "1/other": item}):
        with pytest.raises(ValueError):
            origin_figures.compare(src, changed, preserve=True)
        with pytest.raises(ValueError):
            origin_figures.compare(src, changed, edited=["1/chart"])
    with pytest.raises(ValueError):
        origin_figures.compare({}, {}, preserve=True)


def test_origin_preservation_requires_fresh_private_real_package(tmp_path):
    # A synthetic inventory cannot establish ownership of the preview part.
    # Exercise the positive contract and both one-sided stale cases using actual
    # saved Origin project streams and their real EMFs, without launching Office.
    from zipfile import ZipFile
    from copy import deepcopy
    from origin_package import scan, replace, digest

    source = Path(__file__).resolve().parents[2] / "docs/gallery/output/xas/figure.pptx"
    inventory = scan(source)
    old, fresh = inventory["1/xanes"], inventory["1/edge"]
    original = digest(source.read_bytes())
    for role in ("ole", "emf"):
        partial = tmp_path / f"stale-{role}.pptx"
        with ZipFile(source) as src, ZipFile(partial, "w") as dst:
            for info in src.infolist():
                data = src.read(fresh[role] if info.filename == old[role] else info.filename)
                dst.writestr(deepcopy(info), data)
        with pytest.raises(ValueError, match="Expected both Origin project and preview to change"):
            origin_figures.compare(source, partial, edited=["1/xanes"])
    result = tmp_path / "fresh.pptx"
    replace(source, source, {"1/xanes": "1/edge"}, result)
    changes = origin_figures.compare(source, result, edited=["1/xanes"])
    assert {"contents_sha256", "emf_sha256"}.issubset(changes["1/xanes"])
    assert all(not v for key, v in changes.items() if key != "1/xanes")
    assert digest(source.read_bytes()) == original


def test_plot_summary_uses_only_simple_dataset_names():
    class Probe:
        def lt_float(self, expr):
            return {"count(Book2_J)": 361, "min(Book2_J)": 0, "max(Book2_J)": 2}[expr]

    assert origin_figures._plot_summary(Probe(), "Book2_J") == {
        "dataset": "Book2_J", "valid_count": 361, "minimum": 0, "maximum": 2}
    assert origin_figures._plot_summary(Probe(), "not a simple name") == {"dataset": "not a simple name"}


@pytest.mark.parametrize("version", [10.3, 10.4])
def test_origin_transfer_overrides_minimal_settings_and_restores_after_error(version):
    class Host:
        def __init__(self):
            self.values = {"page.savewks": 2, "@SOW": 0, "@V": version}
            if version >= 10.35:
                self.values.update({"@SOWA": 0, "@SOWO": 0})

        def activate(self):
            pass

        def lt_float(self, name):
            return self.values[name]

        def lt_exec(self, script):
            for assignment in script.rstrip(";").split(";"):
                key, value = assignment.split("=")
                self.values[key] = int(value)

    host = Host()
    original = host.values.copy()
    with pytest.raises(RuntimeError, match="paste"), origin_figures.workbook_copy(host, host):
        assert all(value == 1 for key, value in host.values.items() if key != "@V")
        raise RuntimeError("paste")
    assert host.values == original


def test_worksheet_summary_reports_only_actual_sheets_and_formula_positions():
    from types import SimpleNamespace

    class Book(list):
        name = "Book1"

    sheet = SimpleNamespace(name="Sheet1", rows=5, cols=2, obj=[
        SimpleNamespace(GetStrProp=lambda key: ""),
        SimpleNamespace(GetStrProp=lambda key: "col(A)*2"),
    ])
    assert origin_figures._worksheet_summary(SimpleNamespace(pages=lambda kind: [])) == []
    result = origin_figures._worksheet_summary(SimpleNamespace(pages=lambda kind: [Book([sheet])]))
    assert result == [{"book": "Book1", "sheet": "Sheet1", "rows": 5, "columns": 2, "formula_columns": [2]}]


def test_dynamic_zoom_requires_source_and_explicit_window(tmp_path):
    from origin_lens import read_xy

    request_text = "不能做成圈我拖动圈曲线的小圈，大圈数据视图也跟着变化的吗"
    assert route(request_text)["route"] == "origin_lens"
    assert route("拖住放大圈不行，只有圈动线不动")["route"] == "origin_lens"
    assert route("小圈往下移，不要联动放大窗")["route"] != "origin_lens"
    assert run_request(request_text)["status"] == "needs_input"
    csv = tmp_path / "data.csv"
    csv.write_text("X,Y,Z\n1,2,3\n2,5,8\n")
    assert read_xy(csv)[1] == [(1, 2), (2, 5), (3, 8)]
    csv.write_text("X,Y\n1,NaN\n2,3\n")
    with pytest.raises(ValueError):
        read_xy(csv)


def test_extract_requires_current_content_and_new_path(tmp_path, monkeypatch):
    from zipfile import ZipFile

    import origin_package

    source, output = tmp_path / "deck.pptx", tmp_path / "embedded.opju"
    binary = b"CPYUA test fixture"
    sha = origin_package.digest(binary)
    with ZipFile(source, "w") as archive:
        archive.writestr("ole.bin", binary)
    monkeypatch.setattr(origin_figures, "scan", lambda path: {"1/A": {"ole": "ole.bin", "contents_sha256": sha}})
    monkeypatch.setattr(origin_package, "contents", lambda payload: payload)
    for key, expected in [("1/B", sha), ("1/A", "wrong")]:
        with pytest.raises(ValueError):
            origin_figures.extract_panel(source, key, expected, output)
        assert not output.exists()
    assert not origin_figures.extract_panel(source, "1/A", sha, output)["data_verified"]
    assert output.read_bytes() == binary
    with pytest.raises(ValueError):
        origin_figures.extract_panel(source, "1/A", sha, output)
