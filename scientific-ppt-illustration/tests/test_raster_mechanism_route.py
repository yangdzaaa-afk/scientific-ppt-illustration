# SPDX-License-Identifier: MIT
"""A request for editable *output* is not a patch to an unnamed deck."""
from hashlib import sha256
import json
from pathlib import Path
import sys
from zipfile import ZipFile

from lxml import etree
from PIL import Image, ImageDraw
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from scientific_ppt import plan_request, run_request


DRAW = "把图中的电催化反应机理用原生PPT重绘，所有的箭头与分子都可编辑"
LOCAL = "按现有PPT做个局部修改，只把反应箭头改成蓝色"


def raster(tmp, ext="png"):
    source = tmp / ("source." + ext)
    # Deliberately recoverable as simple geometry; pixels have NO chemical semantics.
    im = Image.new("RGB", (180, 90), "white")
    draw = ImageDraw.Draw(im)
    draw.rectangle((10, 20, 50, 50), fill="#123456")
    draw.rectangle((110, 20, 145, 50), fill="#662222")
    im.save(source)
    return source


def deck(tmp):
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.util import Mm
    p = tmp / "existing.pptx"
    ppt = Presentation()
    slide = ppt.slides.add_slide(ppt.slide_layouts[6])
    for name, x in [("Arrow", 10), ("Other", 60)]:
        obj = slide.shapes.add_shape(MSO_SHAPE.RIGHT_ARROW, Mm(x), Mm(15), Mm(25), Mm(10))
        obj.name = name
        obj.fill.solid()
        obj.fill.fore_color.rgb = RGBColor.from_string("662222")
    ppt.save(p)
    return p


@pytest.mark.parametrize("phrase,ext,chemical", [
    (DRAW, "png", True),
    ("把图中的反应机理重绘一下，分子和箭头可在PPT里改", "jpeg", True),
    ("照这张图把分子与机理箭头重画成原生 PPT", "jpg", True),
    ("照这个图把有机合成路线重画，电子箭头和分子要能编辑", "png", True),
    ("把图中结构重画成可编辑PPT", "jpg", False),
    ("照这个图画成可编辑PPT", "jpeg", False),
    ("把图中的反应机理重绘成原生 PPT，但不要从图里推断分子结构", "png", True),
])
def test_visual_redraw_is_source_bound_not_a_local_patch(tmp_path, phrase, ext, chemical):
    image = raster(tmp_path, ext)
    plan = plan_request(phrase, sources=[image])
    assert plan["route"]["route"] == "reference_figure_reconstruction"
    hand = plan["reference_inspection"]
    assert hand["user_request"] == phrase
    assert hand["sha256"] == sha256(image.read_bytes()).hexdigest()
    assert ("chemistry_handoff" in hand) == chemical
    if chemical:
        c = hand["chemistry_handoff"]
        assert c["reference_sha256"] == hand["sha256"]
        assert c["visual"]["sources"] == [str(image.resolve()), "reviewed-plan.json"]
        assert "organic_mechanism" in c["chemical_model"]["route"] and "not a bond graph" in c["boundary"]
        out = tmp_path / "should-not-exist"
        state = run_request(phrase, sources=[image], destination=out)
        assert state["status"] == "needs_input" and not out.exists()
        assert state["reference_inspection"]["automatic_limit"].startswith("Flat primitives")


@pytest.mark.parametrize("phrase", [
    "把参考图中间的分子单独重画成可编辑PPT，不要改其他地方",
    "图中的反应机理不是要重绘，检查是否有问题",
    "请按图中结构重绘，其中的分子需在ChemDraw里修改",
    "请按图中的反应机理重绘，并推断缺失的中间体",
])
def test_local_negated_or_unsupported_chemistry_never_creates_a_deck(tmp_path, phrase):
    image = raster(tmp_path)
    p = plan_request(phrase, sources=[image])
    assert p.get("source_role_issue") and not p.get("reference_inspection")
    out = tmp_path / "should-not-write"
    assert run_request(phrase, sources=[image], destination=out)["status"] == "needs_input"
    assert not out.exists()


@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("phrase", [DRAW, LOCAL])
def test_pptx_and_reference_are_not_a_plan_or_a_patch(tmp_path, reverse, phrase):
    image, ppt = raster(tmp_path), deck(tmp_path)
    inputs = [ppt, image] if reverse else [image, ppt]
    before = [x.read_bytes() for x in inputs]
    p = plan_request(phrase, sources=inputs)
    assert "existing editable deck" in p["source_role_issue"] and not p.get("reference_inspection")
    dst = tmp_path / "never.pptx"
    ops = [{"slide": 1, "name": "Arrow", "fill_rgb": "0077DD"}] if phrase == LOCAL else None
    assert run_request(phrase, sources=inputs, destination=dst, operations=ops)["status"] == "needs_input"
    assert not dst.exists() and [x.read_bytes() for x in inputs] == before


def test_real_single_pptx_scoped_edit_still_edits_only_selected_shape(tmp_path):
    from pptx import Presentation
    ppt = deck(tmp_path)
    before = ppt.read_bytes()
    p = plan_request(LOCAL, sources=[ppt])
    assert p["route"]["route"] == "localized_style_edit" and not p.get("reference_inspection")
    dst = tmp_path / "edited.pptx"
    ops = [{"slide": 1, "name": "Arrow", "fill_rgb": "0077DD"}]
    assert run_request(LOCAL, sources=[ppt], destination=dst, operations=ops)["status"] == "succeeded"
    shapes = Presentation(dst).slides[0].shapes
    assert {s.name: str(s.fill.fore_color.rgb) for s in shapes} == {"Arrow": "0077DD", "Other": "662222"}
    assert ppt.read_bytes() == before


def test_bound_visual_plan_compiles_independent_native_geometry_not_the_page_image(tmp_path):
    image = raster(tmp_path, "jpeg")
    before = image.read_bytes()
    req = "照这张图把分子与机理箭头重画成原生 PPT"
    cfg = tmp_path / "reviewed-plan.json"
    # Reviewed positions in a schematic fixture, NOT asserted molecular identities.
    spec = {"source": image.name, "sha256": sha256(before).hexdigest(), "scene_ir": {
        "schema_version": 1, "page": {"width": 180, "height": 90},
        "objects": [{"id": name, "type": "rect",
                     "geometry": {"x": x, "y": 20, "width": w, "height": 30},
                     "style": {"fill": rgb, "stroke": None}}
                    for name, x, w, rgb in [("unassigned-left",10,40,"123456"),("unassigned-right",110,35,"662222")]]}}
    cfg.write_text(json.dumps(spec))
    out = tmp_path / "result"
    assert run_request(req, sources=[image, cfg], destination=out)["status"] == "succeeded"
    assert json.loads((out/"reconstruction.json").read_text())["backend"] == "scene_ir"
    with ZipFile(out / "figure.pptx") as z:
        assert not any(n.startswith("ppt/media/") for n in z.namelist())
        slide = etree.fromstring(z.read("ppt/slides/slide1.xml"))
        assert len(slide.xpath("//*[local-name()='sp']")) == 2
    assert before == image.read_bytes()
    # A legitimate plan for different bytes is not authority for this image.
    spec["sha256"] = "0" * 64
    cfg.write_text(json.dumps(spec))
    wrong = tmp_path / "wrong"
    assert run_request(req, sources=[image,cfg],destination=wrong)["status"] == "failed"
    assert not (wrong / "figure.pptx").exists()


@pytest.mark.parametrize("mode", ["one-rectangle", "hybrid"])
def test_all_editable_scheme_cannot_be_downgraded_by_reviewed_plan(tmp_path, mode):
    image = raster(tmp_path)
    cfg = tmp_path / "object-plan.json"
    spec = {"source": image.name, "width_mm": 100, "sha256": sha256(image.read_bytes()).hexdigest(),
            "objects": [{"id":"one","kind":"rect","box_px":[10,15,25,25],"fill":"884422"}]}
    if mode == "hybrid":
        # Valid hybrid (two genuine native shapes + one local image); cannot silently change an all-native request.
        detail = tmp_path / "detail.png"
        Image.new("RGB",(15,15),"blue").save(detail)
        spec["delivery_mode"] = "Hybrid"
        spec["objects"] += [{"id":"two","kind":"rect","box_px":[60,15,25,25],"fill":"888888"},
                            {"id":"detail","kind":"image","asset":detail.name,"sha256":sha256(detail.read_bytes()).hexdigest(),
                             "box_px":[110,20,20,20]}]
    cfg.write_text(json.dumps(spec))
    dst = tmp_path / "rejected"
    assert run_request(DRAW,sources=[image,cfg],destination=dst)["status"] == "failed"
    assert not (dst / "figure.pptx").exists()
    if mode == "hybrid":
        allowed = "按图中的反应机理重绘为PPT，所有箭头都可编辑，分子保留局部位图"
        assert not plan_request(allowed,sources=[image])["reference_inspection"]["chemistry_handoff"]["require_split_native"]
        assert run_request(allowed,sources=[image,cfg],destination=tmp_path/"allowed")["status"] == "succeeded"


def test_unsupported_followup_is_not_silently_lost(tmp_path):
    image = raster(tmp_path)
    state = run_request(DRAW+"，然后导出 PDF",sources=[image],destination=tmp_path/"no-partial")
    assert state["status"] == "needs_input"
    assert [s["route"] for s in state["requested_deliverables"]] == ["reference_figure_reconstruction","figure_print"]
    assert not (tmp_path / "no-partial").exists()
