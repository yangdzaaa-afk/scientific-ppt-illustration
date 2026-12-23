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
