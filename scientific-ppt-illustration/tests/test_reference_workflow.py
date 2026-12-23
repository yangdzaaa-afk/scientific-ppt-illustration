# SPDX-License-Identifier: MIT
import json
import sys
from pathlib import Path

import pytest
from PIL import Image
from pptx import Presentation
from pptx.util import Inches

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from audit_pptx import audit, validate_delivery_mode  # noqa: E402
from figure_reconstruction import describe  # noqa: E402
from query_capabilities import route_task  # noqa: E402
from reference_reconstruction import assess, build, inspect_reference, plan  # noqa: E402


def test_strong_reference_requests_use_dedicated_route():
    result = route_task("用 pptskill 按参考图做一个可拆分编辑的 PPT")
    assert result["route"] == "reference_figure_reconstruction"
    assert result["entry"].endswith("reference_reconstruction.py")
    assert result["forbid_full_slide_picture"] is True
    assert result["review_required"] is True


def test_generic_image_placement_keeps_rendered_route():
    assert route_task("把图片放到 PPT")['route'] == 'image_placement'


def test_reference_workflow_builds_explicit_native_report(tmp_path):
    image = tmp_path / "reference.png"
    Image.new("RGB", (160, 100), "white").save(image)
    request = tmp_path / "request.json"
    spec = {
        "source": image.name,
        "sha256": describe(image.read_bytes())["sha256"],
        "width_mm": 80,
        "delivery_mode": "Native",
        "visual_review": False,
        "objects": [
            {"id": "frame", "kind": "rect", "box_px": [0, 0, 160, 100], "stroke": "333333"},
            {"id": "label", "kind": "label", "box_px": [20, 20, 80, 20], "text": "CO_{2}", "size_pt": 10},
        ],
    }
    request.write_text(json.dumps(spec), "utf-8")
    inspected = inspect_reference(image)
    assert inspected["requires_explicit_objects"] is True
    assert plan(request)["object_count"] == 2
    report = build(request, tmp_path / "output")
    assert report["workflow"] == "reference_figure_reconstruction"
    assert report["delivery_mode"] == "Native"
    assert report["reference_image_used"] is False
    assert report["quality_gate"]["reference_visual_comparison"] == "not_run"
    assert (tmp_path / "output/figure.pptx").is_file()


def test_native_mode_rejects_picture_delivery(tmp_path):
    path = tmp_path / "picture.pptx"
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    image = tmp_path / "image.png"
    Image.new("RGB", (20, 20), "red").save(image)
    slide.shapes.add_picture(str(image), 0, 0, prs.slide_width, prs.slide_height)
    prs.save(path)
    report = validate_delivery_mode(path, "Native", require_split=True)
    assert report["top_level_picture_count"] == 1
    assert report["full_slide_pictures"]
    assert report["rendered_only_candidate"] is True
    assert report["errors"]
    assert any("Split-editable" in error for error in report["errors"])


def test_hybrid_report_records_picture_boundary(tmp_path):
    path = tmp_path / "hybrid.pptx"
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    image = tmp_path / "image.png"
    Image.new("RGB", (20, 20), "red").save(image)
    slide.shapes.add_picture(str(image), Inches(1), Inches(1), Inches(2), Inches(2))
    prs.save(path)
    assert audit(path, require_split=True)["errors"]
    assert audit(path)["delivery_mode"] == "Rendered"
    for i in range(2):
        slide.shapes.add_textbox(Inches(4), Inches(i+1), Inches(1), Inches(1)).text = str(i)
    prs.save(path)
    report = validate_delivery_mode(path, "Hybrid", require_split=True)
    assert report["delivery_mode"] == "Hybrid"
    assert report["top_level_picture_count"] == 1
    assert not report["errors"]


def test_rotated_picture_is_unknown_and_cannot_pass_split_gate(tmp_path):
    path = tmp_path / "rotated.pptx"
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    image = tmp_path / "image.png"
    Image.new("RGB", (20, 20), "red").save(image)
    picture = slide.shapes.add_picture(str(image), 0, 0, prs.slide_width, prs.slide_height)
    picture.rotation = 10
    prs.save(path)
    report = validate_delivery_mode(path, "Hybrid", require_split=True)
    assert report["top_level_picture_count"] == 1
    assert report["picture_coverage_unknown"]
    assert any("could not be verified" in error for error in report["errors"])


def test_assess_separates_structural_pass_from_visual_fidelity(tmp_path):
    image = tmp_path / "reference.png"
    Image.new("RGB", (80, 60), "white").save(image)
    pptx = tmp_path / "old.pptx"
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    slide.shapes.add_textbox(0, 0, Inches(1), Inches(1)).text = "legacy"
    prs.save(pptx)
    (tmp_path / "reconstruction.json").write_text(json.dumps({
        "objects": [{"annotation": {"kind": "ellipse"}}],
        "powerpoint_validation": "not_run",
    }), "utf-8")
    result = assess(pptx)
    assert result["structural_errors"] == []
    assert result["visual_fidelity"] == "unverified"
    assert any("Native/Hybrid/Rendered" in item for item in result["quality_findings"])
    assert any("primitive-only" in item for item in result["quality_findings"])


def surface_request(folder, host=False):
    # Blank coordinate fixture, not a reference resemblance benchmark.
    src = folder / "bounds.png"
    Image.new("RGB", (500, 300), "white").save(src)
    spec = dict(
        source=src.name, sha256=describe(src.read_bytes())["sha256"], width_mm=100,
        visual_review=host, review_regions={"patch": [20, 80, 450, 210]},
        objects=[
            dict(kind="surface", id="patch", corners_px=[[155, 90], [445, 124], [328, 258], [36, 196]],
                 diameters_px=[32, 39], colors=[["397B96"] * 10 for _ in range(7)]),
            dict(kind="path", id="fade", path_px=[["M", 40, 60], ["L", 105, 63],
                 ["L", 105, 37], ["Z"]], fill=dict(stops=[[0, "E38747", 0], [100, "E38747", 95]])),
            dict(kind="sphere", id="marker", box_px=[87, 31, 38, 38], fill="E38747"),
            dict(kind="path", id="arrow", path_px=[["M", 130, 50], ["Q", 186, 10, 242, 58]],
                 arrow=True, stroke="293B4D", dash="dash"),
            dict(kind="label", role="equation", id="variable", box_px=[249, 32, 64, 38],
                 text="E_c", size_pt=14, italic=True),
            dict(kind="label", id="index", box_px=[20, 104, 42, 26], text="A", size_pt=10, rotation=-90),
        ])
    config = folder / "spec.json"
    config.write_text(json.dumps(spec), "utf8")
    return config


def test_native_projected_surface_and_equation(tmp_path):
    config = surface_request(tmp_path)
    assert plan(config)["expanded_object_count"] == 75
    report = build(config, tmp_path / "out")
    assert report["delivery_status"] == "draft_pending_visual_review"
    deck = Presentation(tmp_path / "out/figure.pptx")
    shapes = deck.slides[0].shapes
    assert len(shapes) == 75
    assert shapes[0].name == "patch/0/0" and shapes[69].name == "patch/6/9"
    assert shapes[69].width > shapes[0].width
    assert shapes[0]._element.xpath("count(.//a:gradFill)") == 1
    assert shapes[0]._element.xpath(".//a:outerShdw")
    assert shapes[70]._element.xpath(".//a:alpha[@val='0']")
    assert shapes[72]._element.xpath(".//a:prstDash[@val='dash']")
    assert shapes[73].text == "Ec"
    assert shapes[73]._element.xpath(".//a:rPr[@baseline='-25000']")
    assert shapes[74].rotation == 270
    assert report["delivery_boundary"]["native_objects"] == 75
    assert not report["quality_gate"]["visual_risks"]


def test_hybrid_requires_real_independent_asset(tmp_path):
    config = surface_request(tmp_path)
    spec = json.loads(config.read_text())
    spec.update(delivery_mode="Hybrid")
    config.write_text(json.dumps(spec))
    with pytest.raises(ValueError, match="actual local"):
        build(config, tmp_path / "out")
    img = tmp_path / "detail.png"
    Image.new("RGB", (30, 30), "blue").save(img)
    spec["objects"].append(dict(id="detail", kind="image", asset=img.name,
                                sha256=describe(img.read_bytes())["sha256"], box_px=[425, 10, 30, 30]))
    config.write_text(json.dumps(spec))
    report = build(config, tmp_path / "out")
    assert report["delivery_mode"] == "Hybrid"
    assert report["rendered_components"] == ["detail"]
    assert report["reference_slide"] is None
    assert report["delivery_boundary"]["native_objects"] == 75


def test_visual_risks_and_region_localization(tmp_path):
    from figure_reconstruction import visual_risks, compare_regions
    items = [
        dict(id="foo_plane", kind="path", path_px=[["M", 0, 0], ["L", 60, 0], ["L", 0, 60], ["Z"]]),
        dict(id="foo_ball_1", kind="ellipse", box_px=[36, 36, 8, 8]),
        dict(id="foo_ball_2", kind="ellipse", box_px=[6, 6, 8, 8]),
        dict(id="foo_free", kind="ellipse", box_px=[36, 36, 8, 8]),
        dict(id="label", kind="label", text="t_c"),
    ]
    risks = visual_risks(items)
    assert risks[0]["risk"] == "literal_script_marker"
    assert risks[1]["examples"] == ["foo_ball_1"]
    original = Image.new("RGB", (80, 40), "white")
    original.save(tmp_path / "export.png")
    original.paste("black", (45, 0, 62, 40))
    original.save(tmp_path / "reference.png")
    rows = compare_regions(tmp_path / "reference.png", tmp_path / "export.png", [0, 0, 80, 40],
                           {"left": [0, 0, 40, 40], "right": [40, 0, 40, 40]})
    assert rows[0]["region"] == "right" and rows[0]["possible_detail_loss"]
    assert rows[1]["mean_abs_rgb_0_255"] == 0


def test_original_prompt_resolves_without_hijacking_other_pptskill_requests():
    from query_capabilities import query, read_catalog
    rows = read_catalog()
    assert query(rows, text="用pptskill做一个这个图")[0]["id"] == "C128"
    assert route_task("用pptskill改第三页单个原子颜色")["route"] != "reference_figure_reconstruction"
    assert route_task("用pptskill把图片放到 PPT")["route"] == "image_placement"


def test_shared_particle_pattern_is_reviewed_without_rewriting():
    from figure_reconstruction import visual_risks
    items = [dict(id=f"{prefix}_label_{i}", kind="label", text=label,
                  box_px=[offset + 5*i, i*10, 5, 10])
             for prefix, offset in (("A", 10), ("B", 120))
             for i, label in enumerate(["A", "B", "C", "D"])]
    assert visual_risks(items)[0]["risk"] == "repeated_label_layout"
    items[-1]["text"] = "different"
    assert not visual_risks(items)


def test_split_without_mode_rejects_overlays_and_near_full_picture(tmp_path):
    path = tmp_path / "overlay.pptx"
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    image = tmp_path / "image.png"
    Image.new("RGB", (20, 20), "red").save(image)
    slide.shapes.add_picture(str(image), 0, 0, int(.99*prs.slide_width), prs.slide_height)
    for i in range(2):
        slide.shapes.add_textbox(Inches(4), Inches(i+1), Inches(1), Inches(1)).text = str(i)
    prs.save(path)
    assert audit(path)["delivery_mode"] == "Hybrid"
    assert any("near-full" in e for e in audit(path, require_split=True)["errors"])
    assert validate_delivery_mode(path, "Native")["errors"]
