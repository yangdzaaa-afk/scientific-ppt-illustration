# SPDX-License-Identifier: MIT
"""Check scientific grouping, physical text sizes and protected manual items."""

import sys
from pathlib import Path

import pytest
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Mm, Pt

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from edit_native import patch_pptx
from evidence_layout import plan
from panel_flow import balanced


def _source(path):
    deck = Presentation()
    deck.slide_width = Mm(178)
    deck.slide_height = Mm(126)
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    for i, (name, width) in enumerate(
        [("design", 86), ("sample", 50), ("key", 7), ("control", 64)]
    ):
        shape = slide.shapes.add_shape(
            MSO_SHAPE.RECTANGLE, Mm(5), Mm(5 + 26 * i), Mm(width), Mm(25)
        )
        shape.name = name
        p = shape.text_frame.paragraphs[0]
        p.font.size = Pt(9)
        run = p.add_run()
        run.text = name
        if name != "sample":
            run.font.size = Pt(10)
    deck.save(path)


def _flow(flow="publication"):
    return {
        "flow": flow,
        "region_mm": [9, 4, 160, 118],
        "gap_mm": 2,
        "print_width_mm": 178,
        "min_native_pt": 5,
        "panels": [{"name": name} for name in ("design", "control", "sample")],
        "evidence_layout": {
            "panels": [
                {
                    "id": "control",
                    "role": "control",
                    "shared_axis": "I",
                    "plot_frame": [0.15, 0.16, 0.8, 0.74],
                },
                {"id": "design", "role": "design"},
                {
                    "id": "sample",
                    "role": "performance",
                    "shared_axis": "I",
                    "plot_frame": [0.2, 0.05, 0.76, 0.82],
                },
            ],
            "columns": 2,
            "primary": ["design"],
        },
    }


def _patch(tmp_path, spec):
    src = tmp_path / "original.pptx"
    _source(src)
    dst = tmp_path / "result.pptx"
    report = patch_pptx(src, dst, [{"slide": 1, "reflow": spec}])["changes"][0]
    return report, {s.name: s for s in Presentation(dst).slides[0].shapes}


@pytest.mark.parametrize("flow", ["grid", "balanced", "publication"])
def test_shared_axes_stay_on_second_row_and_align_plot_ink(tmp_path, flow):
    report, shapes = _patch(tmp_path, _flow(flow))
    evidence = report["evidence_layout"]
    assert [(p["id"], p["row"], p["column"]) for p in evidence["panels"]] == [
        ("design", 1, 1),
        ("sample", 2, 1),
        ("control", 2, 2),
    ]
    a, b = shapes["sample"], shapes["control"]
    assert a.top + a.height * 0.05 == pytest.approx(b.top + b.height * 0.16, abs=2)
    assert a.height * 0.82 == pytest.approx(b.height * 0.74, abs=2)
    assert a.width / a.height == pytest.approx(2, abs=1e-5)
    assert a.left + a.width < b.left
    assert shapes["key"].left == Mm(5)
    assert report["panels"][1]["print_estimate"]["native_pt"] == pytest.approx(
        a.text_frame.paragraphs[0].font.size.pt, abs=0.01
    )
    if flow == "publication":
        result = report["publication"]
        scores = [r["score"] for r in result["candidates"]]
        assert len(scores) >= 2 and scores == sorted(scores, reverse=True)
        assert result["selected"]["min_measured_pt"] >= 5


def test_preserved_order_conflict_and_invalid_axis_are_explicit(tmp_path):
    spec = _flow()
    spec["evidence_layout"]["preserve_order"] = True
    with pytest.raises(ValueError, match="preserve_order"):
        _patch(tmp_path, spec)
    assert not (tmp_path / "result.pptx").exists()
    with pytest.raises(ValueError, match="plot_frame"):
        plan([{"id": "a", "shared_axis": "Y", "plot_frame": [0, 0.4, 1, 0.9]}])
    with pytest.raises(ValueError, match="itself"):
        plan([{"id": "a", "paired_with": "a"}])


def test_pairing_honours_row_break_and_spans(tmp_path):
    spec = _flow()
    for row in spec["evidence_layout"]["panels"]:
        row.pop("shared_axis", None)
        row.pop("plot_frame", None)
    spec["evidence_layout"]["panels"][2]["paired_with"] = "control"
    spec["panels"][1]["break_before"] = True
    with pytest.raises(ValueError, match="splits a linked"):
        _patch(tmp_path, spec)
    spec["panels"][1] = {"name": "control", "span": 2}
    with pytest.raises(ValueError, match="enough columns"):
        _patch(tmp_path, spec)
    assert not (tmp_path / "result.pptx").exists()


def test_smaller_print_width_changes_type_constraint(tmp_path):
    spec = dict(_flow(), print_width_mm=60, min_native_pt=7)
    with pytest.raises(ValueError, match="No publication layout fits"):
        _patch(tmp_path, spec)
    spec["min_native_pt"] = 0
    report, shapes = _patch(tmp_path, spec)
    sample = shapes["sample"]
    size = sample.text_frame.paragraphs[0].font.size.pt
    assert report["panels"][1]["print_estimate"]["native_pt"] == pytest.approx(
        size * 60 / 178, abs=0.01
    )


def test_fixed_objects_affect_ranking(tmp_path):
    spec = _flow()
    spec.pop("evidence_layout")
    spec.update(min_native_pt=0, region_mm=[0, 0, 178, 126])
    report, _ = _patch(tmp_path, spec)
    ranking = report["publication"]
    assert max(c["fixed_overlap_mm2"] for c in ranking["candidates"]) > 0
    assert ranking["selected"]["fixed_overlap_mm2"] == 0


def test_balanced_cannot_split_a_joined_row():
    rows = [{"aspect": 1}, {"aspect": 1}, {"aspect": 1, "join_previous": True}]
    assert balanced(rows, [0, 0, 100, 100], 2, 2, 0, 2)[0] == [1, 2]
    with pytest.raises(ValueError, match="No fit"):
        balanced(rows, [0, 0, 100, 100], 2, 2, 0, 1)


def test_compact_native_conserves_content_and_stabilizes(tmp_path):
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    group = slide.shapes.add_group_shape()
    group.name = "mechanism"
    for idx in (1, 2):
        child = group.shapes.add_shape(
            MSO_SHAPE.OVAL, Mm(30 * idx), Mm(30), Mm(15), Mm(15)
        )
        child.rotation = idx * 30
    from origin_package import A, P

    xf = group._element.find(P + "grpSpPr/" + A + "xfrm")
    xf.find(A + "chOff").attrib.update({"x": "0", "y": "0"})
    xf.find(A + "chExt").attrib.update({"cx": str(Mm(116)), "cy": str(Mm(78))})
    group.width, group.height = Mm(116), Mm(78)
    src, first, second = (
        tmp_path / n for n in ("base.pptx", "first.pptx", "second.pptx")
    )
    deck.save(src)
    ops = [
        {
            "slide": 1,
            "reflow": {
                "flow": "publication",
                "panels": [{"name": "mechanism", "compact_native": True}],
            },
        }
    ]
    member = patch_pptx(src, first, ops)["changes"][0]["panels"][0]["members"][0]
    assert member["compact_bounds_emu"][3] < member["before_emu"][3] / 2
    patch_pptx(first, second, ops)
    a = Presentation(first).slides[0].shapes[0]
    b = Presentation(second).slides[0].shapes[0]
    assert a._element.xml == b._element.xml
    assert [s.shape_id for s in group.shapes] == [s.shape_id for s in b.shapes]
    assert [(s.rotation, s.width, s.height) for s in group.shapes] == [
        (s.rotation, s.width, s.height) for s in b.shapes
    ]


def test_unknown_type_is_not_claimed_as_measured(tmp_path):
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    shape = slide.shapes.add_textbox(Mm(1), Mm(1), Mm(40), Mm(8))
    shape.name = "inherited"
    shape.text = "Inherited size"
    src = tmp_path / "theme.pptx"
    deck.save(src)
    ops = [
        {
            "slide": 1,
            "reflow": {"flow": "publication", "panels": [{"name": "inherited"}]},
        }
    ]
    result = patch_pptx(src, tmp_path / "out.pptx", ops)["changes"][0]
    assert result["panels"][0]["print_estimate"] == {"unresolved_runs": 1}
    assert result["publication"]["selected"]["min_measured_pt"] is None
