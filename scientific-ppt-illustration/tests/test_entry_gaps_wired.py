# SPDX-License-Identifier: MIT
"""Wire the WS11 audit gaps into the unified entry (route + run_request).

* P0-1  Origin analysis jobs JSON -> ``origin_analysis.analyze`` -> ``origin_figures.build``
* P0-2  whole-page print/export at a physical width/dpi -> ``figure_print.print_figures``
* P0-3  PPTX micrograph scale bars -> ``micrograph_scale.run`` (not visual_micro)
* P1-1  native motion paths -> ``powerpoint_motion.apply``

Fast tests replace only the desktop step (Origin build / PowerPoint session);
the ``real_*`` tests at the end drive the installed Origin and PowerPoint.
"""
from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import pytest
from PIL import Image
from pptx import Presentation
from pptx.util import Mm

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))

import figure_print  # noqa: E402
import origin_analysis  # noqa: E402
import origin_figures  # noqa: E402
import powerpoint_motion  # noqa: E402
import task_router  # noqa: E402
from scientific_ppt import run_request  # noqa: E402


def _errors(state):
    return [node.get("error") for node in state["nodes"] if node.get("error")]


def _ok(state):
    assert state["status"] == "succeeded", _errors(state)
    assert not state["deliverable_ready"]
    json.dumps(state)
    return state["artifacts"]["result_1"]["metadata"]


# ---------------------------------------------------------------------------
# P0-1  Origin analysis chain
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("text", [
    "用 Origin 对 XPS 的 C1s 谱做分峰拟合，给出峰面积和残差图",
    "对 XPS 数据做 Shirley 背景扣除和分峰",
    "对电化学数据做 DRT 分析",
    "用 Arrhenius 公式拟合活化能",
    "画一个火山图",
    "对 XRD 做 Rietveld 精修",
    "画 Tauc plot 求带隙",
    "用原位拉曼画 operando 等高线图",
    "用 Origin 画自由能台阶图",
    "用 Origin 的散点数据做正态分布拟合和箱线图",
    "用 VASP 的 DOS 数据画投影能带图",
    "用 Origin 对电化学阻抗做 EIS 拟合和等效电路",
    "用 Origin 做 PCA 主成分分析",
])
def test_analysis_requests_route_to_origin_curve_analysis(text):
    routed = task_router.route(text)
    assert routed["route"] == "origin_curve_analysis"
    assert routed["primary"] == "scripts/origin_figures.py"
    assert routed["matched_triggers"]
    assert {"C017", "C121"} <= set(routed["capability_ids"])
    assert routed["support"]["implementation_status"] == "partial"


@pytest.mark.parametrize(("text", "expected"), [
    ("画 Nyquist 曲线", "scientific_data_plot"),
    ("帮我用 Origin 画 EIS 曲线", "origin_curve_analysis"),
    ("用我的 Nyquist 数据绘制 EIS 图", "origin_curve_analysis"),
    ("整理数据并计算误差棒", "scientific_data_plot"),
])
def test_existing_origin_requests_keep_their_route(text, expected):
    assert task_router.route(text)["route"] == expected


def test_refused_analysis_request_is_not_routed_to_the_analysis_chain():
    routed = task_router.route("不要用 Origin 做分峰拟合")
    assert routed["route"] != "origin_curve_analysis"
    assert all(row["route"] != "origin_curve_analysis" for row in routed.get("suggestions", []))
    assert task_router.route("不要做分峰拟合，直接画图")["route"] != "origin_curve_analysis"


def _jobs_config(tmp_path):
    jobs = tmp_path / "jobs.json"
    jobs.write_text(json.dumps({"jobs": [
        {"id": "c1s", "mode": "peaks", "source": "c1s.csv"}]}), encoding="utf-8")
    return jobs


def test_jobs_json_runs_analyze_then_origin_build(tmp_path, monkeypatch):
    jobs = _jobs_config(tmp_path)
    calls = []

    def fake_analyze(config, folder):
        calls.append(("analyze", Path(config), Path(folder)))
        folder.mkdir(parents=True)
        (folder / "c1s.csv").write_text("X,Y\n1,0\n", encoding="utf-8")
        (folder / "analysis.json").write_text(
            json.dumps({"c1s": {"results": {"rmse": 0.004, "parameters": {}}}}), encoding="utf-8")
        (folder / "request.json").write_text(json.dumps(
            {"figures": [{"panels": [{"id": "c1s", "source": "c1s.csv"}]}]}), encoding="utf-8")

    def fake_build(config, folder):
        calls.append(("build", Path(config), Path(folder)))
        folder.mkdir(parents=True, exist_ok=False)
        (folder / "figures.pptx").write_bytes(b"pptx-bytes")
        (folder / "index.json").write_text(
            json.dumps({"source_base": "../derived", "figures": []}), encoding="utf-8")

    monkeypatch.setattr(origin_analysis, "analyze", fake_analyze)
    monkeypatch.setattr(origin_figures, "build", fake_build)
    out = tmp_path / "deck"
    text = "用 Origin 对 XPS 的 C1s 谱做分峰拟合，给出峰面积和残差图"
    assert run_request(text, sources=[jobs], destination=out)["status"] == "needs_input"
    assert not calls and not out.exists()
    state = run_request(text, sources=[jobs], destination=out, allow_host=True)
    meta = _ok(state)
    assert meta["route"] == "origin_curve_analysis"
    assert [entry[0] for entry in calls] == ["analyze", "build"]
    assert calls[0][1] == jobs.resolve()          # the frozen jobs JSON
    assert calls[1][1].name == "request.json" and calls[1][1].parent.name == "derived"
    # Derived tables travel with the bundle and index.json resolves after the rename.
    assert (out / "analysis" / "analysis.json").is_file()
    assert (out / "analysis" / "c1s.csv").is_file()
    assert json.loads((out / "index.json").read_text(encoding="utf-8"))["source_base"] == "analysis"
    assert meta["output"] == str((out / "figures.pptx").resolve())
    assert meta["report"]["derived"] == "analysis" and meta["report"]["jobs"] == ["c1s"]
    assert meta["report"]["analysis"]["c1s"]["results"]["rmse"] == 0.004
    assert meta["bundle"] is True and meta["status"] == "candidate_written"


def test_figures_request_keeps_the_existing_build_only_path(tmp_path, monkeypatch):
    recipe = tmp_path / "figures.json"
    recipe.write_text(json.dumps(
        {"figures": [{"panels": [{"id": "p", "source": "x.csv"}]}]}), encoding="utf-8")
    calls = []

    def fake_build(config, folder):
        calls.append(Path(config))
        folder.mkdir(parents=True)
        (folder / "figures.pptx").write_bytes(b"pptx")
        (folder / "index.json").write_text(json.dumps({"source_base": ".."}), encoding="utf-8")

    monkeypatch.setattr(origin_figures, "build", fake_build)
    monkeypatch.setattr(origin_analysis, "analyze",
                        lambda *args: pytest.fail("a figures request must not run analyze"))
    out = tmp_path / "deck"
    meta = _ok(run_request("用 Nyquist 数据绘制 EIS 图", sources=[recipe],
                           destination=out, allow_host=True))
    assert calls == [recipe.resolve()]
    assert meta["report"] == {"edit_writeback": "not tested", "visual_validation": "not_run"}


def test_failed_analysis_leaves_no_partial_output(tmp_path, monkeypatch):
    jobs = _jobs_config(tmp_path)

    def fake_analyze(config, folder):
        folder.mkdir(parents=True)
        (folder / "request.json").write_text("{}", encoding="utf-8")

    def fake_build(config, folder):
        folder.mkdir(parents=True)
        (folder / "figures.pptx").write_bytes(b"partial")
        raise RuntimeError("Origin build failed")

    monkeypatch.setattr(origin_analysis, "analyze", fake_analyze)
    monkeypatch.setattr(origin_figures, "build", fake_build)
    out = tmp_path / "deck"
    state = run_request("对 XPS 数据做 Shirley 背景扣除和分峰", sources=[jobs],
                        destination=out, allow_host=True)
    assert state["status"] == "failed" and "Origin build failed" in str(_errors(state))
    assert not out.exists()


def test_analysis_rejects_an_opju_destination(tmp_path, monkeypatch):
    jobs = _jobs_config(tmp_path)
    monkeypatch.setattr(origin_analysis, "analyze",
                        lambda *args: pytest.fail("must be rejected before analyze"))
    out = tmp_path / "deck.opju"
    state = run_request("对电化学数据做 DRT 分析", sources=[jobs], destination=out, allow_host=True)
    assert state["status"] == "failed" and "bundle directory" in str(_errors(state))
    assert not out.exists()


# ---------------------------------------------------------------------------
# P0-2  figure_print (whole-page print/export)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("text", [
    "把 figures.pptx 按 180 mm 宽导出 PDF 和 600 dpi PNG，检查分辨率",
    "把 PPT 每页导出成 300 dpi TIFF 用于投稿",
    "把幻灯片按 180 mm 宽导出 PDF 和 TIFF",
])
def test_print_requests_route_to_figure_print(text):
    routed = task_router.route(text)
    assert routed["route"] == "figure_print"
    assert routed["primary"] == "scripts/figure_print.py"
    assert "C075" in routed["capability_ids"]
    assert routed["support"]["execution_boundary"] == "figure_print.print_figures"


@pytest.mark.parametrize("text", [
    "用 Origin 导出 300 dpi 的图",
    "把 Origin 里所有图页批量导出 300 dpi 的 TIFF",
    "不要做文献汇报，只检查导出的 PDF",
    "检查导出的 PDF 字体、矢量图和图片分辨率",
])
def test_origin_exports_and_pdf_checks_stay_off_figure_print(text):
    assert task_router.route(text)["route"] != "figure_print"
    assert "figure_print" not in [row["route"] for row in task_router.route(text).get("suggestions", [])]


def test_figure_print_parameters_are_parsed_from_request_text():
    from route_support import figure_print_parameters

    assert figure_print_parameters(
        "把 figures.pptx 按 180 mm 宽导出 PDF 和 600 dpi PNG，检查分辨率"
    ) == {"width_mm": 180.0, "dpi": 600, "formats": ["pdf", "png"]}
    assert figure_print_parameters("把第 2 页按 18 cm 宽导出 300 dpi TIFF") == {
        "width_mm": 180.0, "dpi": 300, "formats": ["tif"], "slides": [2]}
    assert figure_print_parameters("宽 88 mm 导出投稿 PDF") == {"width_mm": 88.0, "formats": ["pdf"]}
    assert figure_print_parameters("导出位图") == {"formats": ["png"]}
    routed = task_router.route("把 figures.pptx 按 180 mm 宽导出 PDF 和 600 dpi PNG，检查分辨率")
    assert routed["parameters"]["print"] == {"width_mm": 180.0, "dpi": 600, "formats": ["pdf", "png"]}


def _print_deck(path, image):
    deck = Presentation()
    deck.slide_width, deck.slide_height = Mm(254), Mm(127)
    for _ in range(2):
        slide = deck.slides.add_slide(deck.slide_layouts[6])
        slide.shapes.add_picture(str(image), Mm(10), Mm(10), Mm(80), Mm(50))
    deck.save(path)
    return path


def test_figure_print_dispatch_passes_parsed_options(tmp_path, monkeypatch):
    image = tmp_path / "figures.png"
    Image.new("RGB", (320, 200), "red").save(image)
    deck = _print_deck(tmp_path / "figures.pptx", image)
    calls = {}

    def fake_print(source, destination, **options):
        calls.update(source=Path(source), destination=Path(destination), **options)
        destination.mkdir(parents=True)
        (destination / "print.json").write_text(json.dumps({"pages": []}), encoding="utf-8")
        return {"page_count": 2, "reused": 0, "restored_images": 0, "powerpoint_sessions": 1}

    monkeypatch.setattr(figure_print, "print_figures", fake_print)
    out = tmp_path / "export"
    text = "把 figures.pptx 按 180 mm 宽导出 PDF 和 600 dpi PNG，检查分辨率"
    assert run_request(text, sources=[deck], destination=out)["status"] == "needs_input"
    assert not calls
    meta = _ok(run_request(text, sources=[deck], destination=out, allow_host=True))
    assert calls == {"source": deck.resolve(), "destination": out, "slides": None,
                     "width_mm": 180.0, "formats": ("pdf", "png"), "dpi": 600}
    assert meta["route"] == "figure_print"
    assert meta["host_started"] is True and meta["bundle"] is True and meta["review_required"] is True
    assert meta["output"] == str((out / "print.json").resolve())
    assert meta["report"]["print_record"] == "print.json" and meta["report"]["page_count"] == 2


def test_figure_print_spec_source_overrides_text_and_rejects_unknown_keys(tmp_path, monkeypatch):
    deck = tmp_path / "figures.pptx"
    deck.write_bytes(b"pptx")
    spec = tmp_path / "print.json"
    spec.write_text(json.dumps({"width_mm": 90, "formats": ["pdf", "tif"], "dpi": 300, "slides": [2]}),
                    encoding="utf-8")
    seen = {}

    def fake_print(source, destination, **options):
        seen.update(options)
        destination.mkdir(parents=True)
        (destination / "print.json").write_text("{}", encoding="utf-8")
        return {"page_count": 1}

    monkeypatch.setattr(figure_print, "print_figures", fake_print)
    meta = _ok(run_request("把 PPT 每页导出成 300 dpi TIFF 用于投稿", sources=[deck, spec],
                           destination=tmp_path / "export", allow_host=True))
    assert seen == {"slides": [2], "width_mm": 90, "formats": ("pdf", "tif"), "dpi": 300}
    assert meta["report"]["page_count"] == 1
    unknown = tmp_path / "bad.json"
    unknown.write_text(json.dumps({"width_mm": 90, "quality": "high"}), encoding="utf-8")
    state = run_request("把 PPT 每页导出成 300 dpi TIFF 用于投稿", sources=[deck, unknown],
                        destination=tmp_path / "export2", allow_host=True)
    assert state["status"] == "failed" and "Unknown figure_print options" in str(_errors(state))
    assert not (tmp_path / "export2").exists()


# ---------------------------------------------------------------------------
# P0-3  micrograph_scale through the microscopy route
# ---------------------------------------------------------------------------


def _micro_deck(tmp_path):
    from edit_native import patch_pptx
    from origin_package import digest

    image = tmp_path / "tem.png"
    Image.new("RGB", (800, 400), "grey").save(image)
    raw = tmp_path / "raw.pptx"
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    slide.shapes.add_picture(str(image), Mm(10), Mm(10), Mm(100), Mm(50)).name = "TEM"
    deck.save(raw)
    source = tmp_path / "inset.pptx"
    patch_pptx(raw, source, [{
        "slide": 1, "name": "TEM",
        "inset": {"name": "detail", "roi": [0.25, 0.25, 0.5, 0.5], "box_mm": [120, 10, 100, 50]},
    }])
    sha = digest(image.read_bytes())
    specs = [
        {"image": {"name": "TEM"}, "slide": 1, "id": "a", "step": 0.5, "unit": "nm",
         "bar": 100, "sha256": sha},
        {"image": {"name": "detail"}, "slide": 1, "id": "b", "step": 0.5, "unit": "nm",
         "bar": 50, "overview": {"name": "TEM"}, "sha256": sha},
    ]
    return source, specs


@pytest.mark.parametrize("text", [
    "给 TEM 图把比例尺从 50 nm 改成 100 nm 并绑定放大区域",
    "给 TEM 图加 100 nm 比例尺并放大局部区域",
    "用微镜图编辑 PPTX 里的比例尺",
])
def test_scale_bar_requests_route_to_microscopy(text):
    routed = task_router.route(text)
    assert routed["route"] == "microscopy"
    assert routed["primary"] == "scripts/visual_micro.py:run"


def test_pptx_scale_spec_binds_native_bars_through_run_request(tmp_path):
    from edit_native import read_inventory

    source, specs = _micro_deck(tmp_path)
    spec = tmp_path / "scale.json"
    spec.write_text(json.dumps(specs), encoding="utf-8")
    before = source.read_bytes()
    out = tmp_path / "scaled.pptx"
    state = run_request("给 TEM 图把比例尺从 50 nm 改成 100 nm 并绑定放大区域",
                        sources=[source, spec], destination=out)
    meta = _ok(state)
    assert meta["route"] == "microscopy" and meta["host_started"] is False and meta["bundle"] is False
    assert meta["output"] == str(out.resolve()) and meta["review_required"] is True
    assert source.read_bytes() == before
    assert [(row["id"], row["label"], row["expected_mm"]) for row in meta["report"]["panels"]] == [
        ("a", "100 nm", 25.0), ("b", "50 nm", 25.0)]
    assert meta["report"]["review"] == []
    shapes = {row["name"]: row for row in read_inventory(out)["slides"][0]["shapes"]}
    assert shapes["a.bar"]["bounds_emu"][2] == Mm(25) and shapes["b.label"]["text"] == "50 nm"
    assert shapes["b.frame"]["metadata"]["source_sha256"] == specs[0]["sha256"]


def test_pptx_without_spec_is_inspected_and_writes_nothing(tmp_path):
    source, _specs = _micro_deck(tmp_path)
    out = tmp_path / "inspect"
    refused = run_request("给 TEM 图把比例尺从 50 nm 改成 100 nm 并绑定放大区域",
                          sources=[source], destination=out)
    assert refused["status"] == "needs_input" and not out.exists()
    assert "spec" in next(iter(refused["action_registry"]["missing_parameters"].values()))
    meta = _ok(run_request("只读盘点 TEM 图的比例尺", sources=[source], destination=out))
    assert meta["route"] == "microscopy" and meta["status"] == "inspected"
    assert [(row["slide"], row["name"], row["size_px"]) for row in meta["report"]["panels"]] == [
        (1, "TEM", [800, 400]), (1, "detail", [800, 400])]
    assert meta["report"]["review"] == [] and not out.exists()


def test_pptx_source_is_never_read_as_json(tmp_path):
    bad = tmp_path / "broken.pptx"
    bad.write_text("not a presentation", encoding="utf-8")
    out = tmp_path / "out"
    state = run_request("只读盘点 TEM 图的比例尺",
                        sources=[bad], destination=out)
    assert state["status"] == "failed"
    errors = str(_errors(state))
    assert "readable PowerPoint .pptx source" in errors and "UnicodeDecodeError" not in errors
    assert not out.exists()
    empty = tmp_path / "empty.pptx"
    Presentation().save(empty)
    meta = _ok(run_request("只读盘点 TEM 图的比例尺",
                           sources=[empty], destination=tmp_path / "empty_out"))
    assert meta["report"]["panels"] == [] and meta["status"] == "inspected"


def test_stale_scale_spec_fails_without_writing_output(tmp_path):
    source, specs = _micro_deck(tmp_path)
    specs[1]["sha256"] = "0" * 64
    spec = tmp_path / "scale.json"
    spec.write_text(json.dumps(specs), encoding="utf-8")
    out = tmp_path / "scaled.pptx"
    state = run_request("给 TEM 图把比例尺从 50 nm 改成 100 nm 并绑定放大区域",
                        sources=[source, spec], destination=out)
    assert state["status"] == "failed" and "fingerprint mismatch" in str(_errors(state))
    assert not out.exists()


# ---------------------------------------------------------------------------
# P1-1  powerpoint_motion
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("text", [
    "给 PPT 里的分子加上运动路径动画",
    "给这张 PPT 的分子添加运动路径动画",
    "给电子转移过程做 PPT 动画",
    "给一张带分子结构的 PPT 做电子转移动画",
])
def test_motion_requests_route_to_powerpoint_motion(text):
    routed = task_router.route(text)
    assert routed["route"] == "powerpoint_motion"
    assert routed["primary"] == "scripts/powerpoint_motion.py"
    assert "C092" in routed["capability_ids"]
    assert routed["support"]["execution_boundary"] == "powerpoint_motion.apply"


def test_talk_with_animation_and_plain_presentations_are_not_motion_requests():
    assert task_router.route("做一个带动画的组会汇报")["route"] != "powerpoint_motion"
    assert task_router.route("把标签保持在原位")["route"] != "powerpoint_motion"
    assert task_router.route("PPT 动画")["route"] == "powerpoint_motion"


def test_motion_dispatch_requires_host_and_passes_the_request(tmp_path, monkeypatch):
    deck = tmp_path / "molecule.pptx"
    deck.write_bytes(b"pptx")
    operations = [{"slide": 1, "semantic_id": "co", "points_mm": [[0, 0], [20, -15]], "seconds": 2}]
    request = tmp_path / "motion.json"
    request.write_text(json.dumps(operations), encoding="utf-8")
    calls = {}

    def fake_apply(source, ops, output):
        calls.update(source=Path(source), operations=ops, output=Path(output))
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(b"animated")
        return {"source_sha256": "0" * 64, "changed_parts": ["ppt/slides/slide1.xml"],
                "motions": ops}

    monkeypatch.setattr(powerpoint_motion, "apply", fake_apply)
    out = tmp_path / "animated.pptx"
    text = "给 PPT 里的分子加上运动路径动画"
    missing = run_request(text, sources=[deck, request], destination=out)
    assert missing["status"] == "needs_input"
    assert list(missing["action_registry"]["missing_parameters"].values()) == [["allow_host"]]
    assert not calls and not out.exists()
    meta = _ok(run_request(text, sources=[deck, request], destination=out, allow_host=True))
    assert calls == {"source": deck.resolve(), "operations": operations, "output": out}
    assert meta["route"] == "powerpoint_motion" and meta["host_started"] is True
    assert meta["bundle"] is False and meta["review_required"] is True
    assert meta["report"]["changed_parts"] == ["ppt/slides/slide1.xml"]
    assert meta["output"] == str(out.resolve())


def test_motion_without_a_request_json_reports_the_missing_input(tmp_path):
    deck = tmp_path / "molecule.pptx"
    deck.write_bytes(b"pptx")
    state = run_request("给 PPT 里的分子加上运动路径动画", sources=[deck],
                        destination=tmp_path / "animated.pptx", allow_host=True)
    assert state["status"] == "needs_input"
    assert list(state["action_registry"]["missing_parameters"].values()) == [["changes"]]


# ---------------------------------------------------------------------------
# Real desktop verification (skips only when the software is not installed)
# ---------------------------------------------------------------------------


def origin_available() -> bool:
    if sys.platform != "win32":
        return False
    try:
        import originpro
        import win32api  # noqa: F401
        import win32event  # noqa: F401
        import win32process  # noqa: F401
    except ImportError:
        return False
    if not getattr(originpro, "oext", False):
        return False
    if shutil.which("Origin64.exe") or shutil.which("Origin.exe"):
        return True
    for variable in ("ProgramFiles", "ProgramFiles(x86)"):
        root = os.environ.get(variable)
        if root and any(Path(root).glob("OriginLab/*/Origin64.exe")):
            return True
    return False


def powerpoint_available() -> bool:
    if sys.platform != "win32":
        return False
    try:
        import win32com.client  # noqa: F401
    except ImportError:
        return False
    if shutil.which("POWERPNT.EXE"):
        return True
    for variable in ("ProgramFiles", "ProgramFiles(x86)"):
        root = os.environ.get(variable)
        if root and any(Path(root).glob(pattern) for pattern in (
                "Microsoft Office/root/Office*/POWERPNT.EXE", "Microsoft Office/Office*/POWERPNT.EXE")):
            return True
    return False


# Real Origin is opt-in (SPI_REAL_ORIGIN=1): a hidden Origin automation server is
# single-user and contends with any other Origin session on the machine.  The
# chain was verified end-to-end in this environment on 2026-12-25: run_request
# -> analyze -> Origin build wrote figures.pptx plus analysis/ and origin_delivery
# validated the bundle; set the variable to repeat that smoke run.
requires_origin = pytest.mark.skipif(
    not (os.environ.get("SPI_REAL_ORIGIN") == "1" and origin_available()),
    reason="set SPI_REAL_ORIGIN=1 with Origin automation installed")
requires_powerpoint = pytest.mark.skipif(not powerpoint_available(), reason="PowerPoint is not installed")


def _gaussian(x, area, center, fwhm):
    sigma = fwhm / (2 * np.sqrt(2 * np.log(2)))
    return area * np.exp(-0.5 * ((x - center) / sigma) ** 2) / (sigma * np.sqrt(2 * np.pi))


def _c1s_jobs(tmp_path):
    # The synthetic peaks are Gaussian. Fit eta from a 0.3 start rather
    # than imposing a fixed 30% Lorentzian component on both peaks.
    x = np.linspace(292, 280, 161)
    y = 0.05 + _gaussian(x, 6, 284.6, 1.4) + _gaussian(x, 3.2, 286.1, 1.8) + 0.003 * np.sin(x * 11)
    np.savetxt(tmp_path / "c1s.csv", np.column_stack([x, y]),
               header="energy,counts", comments="", delimiter=",", fmt="%.10g")
    jobs = tmp_path / "jobs.json"
    jobs.write_text(json.dumps({"jobs": [{
        "id": "c1s", "source": "c1s.csv", "mode": "peaks", "model": "pseudo_voigt",
        "x": "energy", "y": "counts", "baseline": "shirley", "reverse_x": True,
        "axes": ["Binding energy (eV)", "Intensity (a.u.)"], "residual_axis": "Residual (a.u.)",
        "peaks": [
            {"name": "A", "area": [1, 6, 12], "center": [283.5, 284.6, 285.5],
             "fwhm": [0.5, 1.4, 3], "eta": [0, 0.3, 1]},
            {"name": "B", "area": [0.5, 3, 8], "center": [285.6, 286.1, 287],
             "fwhm": [0.5, 1.8, 3], "eta": [0, 0.3, 1]},
        ],
    }]}), encoding="utf-8")
    return jobs


def test_fixed_c1s_mixing_fraction_is_not_silently_refitted(tmp_path):
    jobs = _c1s_jobs(tmp_path)
    config = json.loads(jobs.read_text(encoding="utf-8"))
    for peak in config["jobs"][0]["peaks"]:
        peak["eta"] = 0.3
    jobs.write_text(json.dumps(config), encoding="utf-8")
    out = tmp_path / "fixed"
    origin_analysis.analyze(jobs, out)
    result = json.loads((out / "analysis.json").read_text(encoding="utf-8"))["c1s"]["results"]
    assert [p["eta"] for p in result["parameters"].values()] == [0.3, 0.3]
    assert result["rmse"] == pytest.approx(0.053929, abs=1e-5)


@requires_origin
def test_real_origin_analysis_jobs_reach_native_build(tmp_path):
    jobs = _c1s_jobs(tmp_path)
    out = tmp_path / "deck"
    state = run_request("用 Origin 对 XPS 的 C1s 谱做分峰拟合，给出峰面积和残差图",
                        sources=[jobs], destination=out, allow_host=True)
    meta = _ok(state)
    assert meta["route"] == "origin_curve_analysis" and meta["bundle"] is True
    report = meta["report"]
    assert report["jobs"] == ["c1s"] and report["derived"] == "analysis"
    results = report["analysis"]["c1s"]["results"]
    params = results["parameters"]
    assert set(params) == {"A", "B"}
    assert params["A"]["area"] == pytest.approx(6.0, rel=0.12)
    assert params["B"]["center"] == pytest.approx(286.1, abs=0.1)
    assert all(p["eta"] < 0.05 for p in params.values())
    assert results["rmse"] < 0.05
    assert (out / "figures.pptx").stat().st_size > 10_000
    assert sorted(p.name for p in (out / "analysis").iterdir()) == [
        "analysis.json", "c1s.csv", "c1s_residual.csv", "request.json"]
    index = json.loads((out / "index.json").read_text(encoding="utf-8"))
    assert index["source_base"] == "analysis" and (out / "analysis" / "c1s.csv").is_file()


@requires_powerpoint
def test_real_powerpoint_print_exports_width_dpi_pdf_and_png(tmp_path):
    image = tmp_path / "figures.png"
    Image.new("RGB", (320, 200), "red").save(image)
    deck = _print_deck(tmp_path / "figures.pptx", image)
    out = tmp_path / "export"
    state = run_request("把 figures.pptx 按 180 mm 宽导出 PDF 和 600 dpi PNG，检查分辨率",
                        sources=[deck], destination=out, allow_host=True)
    meta = _ok(state)
    assert meta["report"]["page_count"] == 2 and meta["report"]["powerpoint_sessions"] == 1
    assert {p.name for p in out.iterdir()} == {
        "print.json", "page-1.pdf", "page-1.png", "page-2.pdf", "page-2.png"}
    record = json.loads((out / "print.json").read_text(encoding="utf-8"))
    assert record["source_mm"] == [254.0, 127.0]
    for page in record["pages"]:
        assert page["width_mm"] == pytest.approx(180.0, abs=0.05)
        assert page["height_mm"] == pytest.approx(90.0, abs=0.1)
        with Image.open(out / page["files"]["png"]["name"]) as raster:
            assert raster.size == (4252, 2126)


@requires_powerpoint
def test_real_powerpoint_motion_authors_a_native_timeline(tmp_path):
    from edit_native import set_semantic_metadata
    from pptx_primitives import Canvas

    canvas = Canvas()
    dot = canvas.ellipse("C", 40, 50, 32, 32, "2E475C")
    group = canvas.group("Molecule", [dot])
    set_semantic_metadata(group, {"id": "co"})
    canvas.presentation.slides.add_slide(canvas.presentation.slide_layouts[6])
    source = tmp_path / "molecule.pptx"
    canvas.save(source)
    operations = [{"slide": 1, "semantic_id": "co", "points_mm": [[0, 0], [20, -15], [50, 0]],
                   "seconds": 2}]
    request = tmp_path / "motion.json"
    request.write_text(json.dumps(operations), encoding="utf-8")
    out = tmp_path / "animated.pptx"
    stamp = source.read_bytes()
    state = run_request("给 PPT 里的分子加上运动路径动画", sources=[source, request],
                        destination=out, allow_host=True)
    meta = _ok(state)
    assert meta["report"]["changed_parts"] == ["ppt/slides/slide1.xml"]
    assert meta["report"]["motions"][0]["shape_id"] == group.shape_id
    assert "L" in meta["report"]["motions"][0]["path"]
    assert source.read_bytes() == stamp
    with ZipFile(out) as archive:
        slide = archive.read("ppt/slides/slide1.xml")
    assert b"animMotion" in slide
