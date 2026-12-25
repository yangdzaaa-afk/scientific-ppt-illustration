# SPDX-License-Identifier: MIT
"""Exercise existing slide reflow and author-directed panel correspondence."""

import json
import sys
from pathlib import Path
from zipfile import ZipFile

import pytest
from docx import Document
from lxml import etree
from PIL import Image
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Mm

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from edit_native import patch_pptx, read_inventory
from figure_revision import revise
from native_scripts import M, A
from word_math import equation


def deck(path, duplicate=False):
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    for i, name in enumerate(["cold", "hot", "cell", "fixed"]):
        shape = slide.shapes.add_shape(
            MSO_SHAPE.RECTANGLE, Mm(10 + 30 * i), Mm(10), Mm(20), Mm(20)
        )
        shape.name = name
        title = slide.shapes.add_textbox(Mm(10 + 30 * i), Mm(2), Mm(20), Mm(6))
        title.name = name + "_label"
        paragraph = title.text_frame.paragraphs[0]
        paragraph.add_run().text = ("a" if duplicate else "abcd"[i]) + " O"
        sub = paragraph.add_run()
        sub.text = "2"
        sub._r.get_or_add_rPr().set("baseline", "-25000")
    slide.shapes.add_shape(
        MSO_SHAPE.OVAL, Mm(45), Mm(15), Mm(10), Mm(10)
    ).name = "inset"
    prs.save(path)


def inventory(path):
    return {r["name"]: r for r in read_inventory(path, slide=1)["slides"][0]["shapes"]}


def plan():
    return {
        "slide": 1,
        "reflow": {
            "region_mm": [0, 40, 120, 90],
            "column_weights": [1, 2],
            "gap_mm": 3,
            "relabel": True,
            "font": "Arial",
            "label_pt": 8,
            "panels": [
                {"name": "cell", "label": "cell_label", "span": 2},
                {"name": "hot", "label": "hot_label", "also": ["inset"]},
                {"name": "cold", "label": "cold_label"},
            ],
        },
    }


def test_reflow_keeps_identity_and_relative_inset(tmp_path):
    src, dst, again = [tmp_path / n for n in ("src.pptx", "dst.pptx", "again.pptx")]
    deck(src)
    before = inventory(src)
    op = plan()
    result = patch_pptx(src, dst, [op])["changes"][0]
    assert result["columns"] == 2
    assert [p["label"]["mark"] for p in result["panels"]] == list("abc")
    after = inventory(dst)
    assert before["fixed"] == after["fixed"]
    assert {k: v["shape_id"] for k, v in before.items()} == {
        k: v["shape_id"] for k, v in after.items()
    }
    assert after["cold_label"]["text"].startswith("c O")
    assert (
        after["cold_label"]["bounds_emu"][2] == 2 * after["hot_label"]["bounds_emu"][2]
    )
    hot = after["hot"]["bounds_emu"]
    inset = after["inset"]["bounds_emu"]
    assert inset[2] == hot[2] / 2
    assert inset[0] - hot[0] == hot[2] / 4
    assert after["cell"]["bounds_emu"][1] < hot[1]
    patch_pptx(dst, again, [op])
    assert inventory(again) == after
    with ZipFile(src) as original, ZipFile(dst) as updated:
        assert all(
            original.read(key) == updated.read(key)
            for key in original.namelist()
            if key not in {"ppt/slides/slide1.xml", "docProps/core.xml"}
        )
        xml = etree.fromstring(updated.read("ppt/slides/slide1.xml"))
        assert (
            len(
                [
                    r
                    for r in xml.iter(A + "rPr")
                    if r.get("baseline") == "-25000" and r.get("sz") == "800"
                ]
            )
            == 3
        )


def test_auto_columns(tmp_path):
    src, dst = tmp_path / "src.pptx", tmp_path / "dst.pptx"
    deck(src)
    op = {
        "slide": 1,
        "reflow": {
            "region_mm": [0, 45, 123, 40],
            "panels": [{"name": name} for name in ("hot", "cell", "cold")],
        },
    }
    assert patch_pptx(src, dst, [op])["changes"][0]["columns"] == 3


@pytest.mark.parametrize(
    "invalid",
    [
        {"region_mm": [0, 0, 1200, 100]},
        {"gap_mm": 90},
        {"column_weights": [0, 1]},
        {"panels": [{"name": "hot", "also": ["hot"]}]},
        {"panels": [{"name": "cold"}]},
        {"panels": [{"name": "unknown"}]},
    ],
)
def test_no_partial_publication(tmp_path, invalid):
    src, dst = tmp_path / "src.pptx", tmp_path / "dst.pptx"
    deck(src)
    original = src.read_bytes()
    op = plan()
    op["reflow"].update(invalid)
    with pytest.raises(ValueError):
        patch_pptx(src, dst, [op])
    assert not dst.exists() and src.read_bytes() == original


@pytest.mark.parametrize("duplicate", [False, True])
def test_panel_checks_are_advisory(tmp_path, monkeypatch, duplicate):
    def render(source, folder, **kwargs):
        folder.mkdir()
        Image.new("RGB", (120, 90), "white").save(folder / "page-1.png")
        return {"renderer": "test"}

    monkeypatch.setattr("figure_panels.preview", render)
    deck(tmp_path / "src.pptx", duplicate)
    doc = Document()
    doc.add_paragraph("@caption", style="Caption")
    doc.add_paragraph("(c) Cold outside caption. See Figure 1b. @eq")
    doc.save(tmp_path / "src.docx")
    op = plan()
    op["reflow"]["relabel"] = not duplicate
    spec = {
        "base": "src.pptx",
        "native_edits": [op],
        "preview_slide": 1,
        "documents": {
            "main.docx": {
                "source": "src.docx",
                "manuscript_edits": {
                    "objects": [
                        {
                            "anchor": "@caption",
                            "id": "scheme_plot",
                            "kind": "Figure",
                            "caption": "(a) Cell. (b) Hot. (b) Cold.",
                        }
                    ],
                    "equations": [
                        {"anchor": "@eq", "id": "path", "expression": {"chem": "O_{2}"}}
                    ],
                },
                "panel_review": {
                    "bookmark": "scheme_plot",
                    "mentions": {
                        "hot": "({mark}) Hot",
                        "cold": "({mark}) Cold",
                        "other": "({mark}) Trace",
                    },
                },
            },
            "SI.docx": {
                "source": "src.docx",
                "panel_review": {"mentions": {"hot": "Figure 1{mark}"}},
            },
        },
    }
    request = tmp_path / "request.json"
    request.write_text(json.dumps(spec), "utf-8")
    report = revise(request, tmp_path / "rev")["documents"]
    checks = report["main.docx"]["panel_checks"]
    assert [c["status"] for c in checks] == (
        ["missing_or_ambiguous_panel_label"] * 3
        if duplicate
        else [
            "found",
            "missing_or_ambiguous_mention",
            "missing_or_ambiguous_panel_label",
        ]
    )
    assert len(report["main.docx"]["review"]) == (3 if duplicate else 2)
    assert bool(report["SI.docx"]["review"]) == duplicate
    assert not (tmp_path / "rev/SI.docx").exists()
    with ZipFile(tmp_path / "rev/main.docx") as z:
        assert (
            etree.fromstring(z.read("word/document.xml")).find(".//" + M + "sSub")
            is not None
        )


def test_native_chemical_and_tensor_indices():
    formula = equation(
        {
            "aligned": [
                {"chem": "SO_{4}^{2−} + 2H^{+} → H_{2}SO_{4}"},
                {"prescript": [{"subsup": ["T", "i", "j"]}, "k", "l"]},
                {"prescript": [{"chem": "C"}, None, "13"]},
            ]
        }
    )
    assert len(list(formula.iter(M + "sSubSup"))) == 2
    assert len(list(formula.iter(M + "sPre"))) == 2
    assert [n.tag for n in formula.find(".//" + M + "sPre")] == [
        M + "sub",
        M + "sup",
        M + "e",
    ]
    assert [n.tag for n in formula.find(".//" + M + "sSubSup")] == [
        M + "e",
        M + "sub",
        M + "sup",
    ]
    first = formula.find(M + "eqArr/" + M + "e")
    assert all(
        run.find(M + "rPr/" + M + "nor") is not None for run in first.iter(M + "r")
    )


@pytest.mark.parametrize(
    "bad",
    [
        {"chem": "^{13}C"},
        {"chem": "C_{2}_{3}"},
        {"chem": "H_{2"},
        {"prescript": ["T", None, None]},
    ],
)
def test_invalid_index(bad):
    with pytest.raises(ValueError):
        equation(bad)


def test_parentheses_across_runs(tmp_path):
    src, dst = tmp_path / "src.pptx", tmp_path / "dst.pptx"
    deck(src)
    prs = Presentation(src)
    title = next(s for s in prs.slides[0].shapes if s.name == "cell_label")
    title.text_frame.clear()
    for token in ["(", "C", ") Cell"]:
        title.text_frame.paragraphs[0].add_run().text = token
    prs.save(src)
    patch_pptx(src, dst, [plan()])
    assert inventory(dst)["cell_label"]["text"] == "(A) Cell"


def test_origin_reflow_only_changes_declared_geometry(tmp_path, monkeypatch):
    from io import BytesIO
    from origin_package import scan
    from figure_revision import _check_origin_positions

    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    icon = tmp_path / "plot.png"
    Image.new("RGB", (120, 60), "white").save(icon)
    shape = slide.shapes.add_ole_object(
        BytesIO(b"origin"),
        "Origin95.Graph",
        Mm(1),
        Mm(2),
        Mm(20),
        Mm(10),
        icon_file=str(icon),
    )
    shape.name = "plot"
    src, dst = tmp_path / "base.pptx", tmp_path / "out.pptx"
    raw = BytesIO()
    prs.save(raw)
    with ZipFile(raw) as old, ZipFile(src, "w") as out:
        for key in old.namelist():
            data = old.read(key)
            if key == "ppt/media/image1.png":
                key = "ppt/media/image1.emf"
                data = bytes(40) + b" EMF" + bytes(80)
            elif key == "ppt/slides/_rels/slide1.xml.rels":
                data = data.replace(b"image1.png", b"image1.emf")
            elif key == "[Content_Types].xml":
                data = data.replace(b'"png"', b'"emf"').replace(
                    b"image/png", b"image/x-emf"
                )
            out.writestr(key, data)
    monkeypatch.setattr("origin_package.contents", lambda data: data)
    changes = patch_pptx(
        src,
        dst,
        [
            {
                "slide": 1,
                "reflow": {"region_mm": [5, 5, 40, 20], "panels": [{"name": "plot"}]},
            }
        ],
    )["changes"]
    old, new = scan(src), scan(dst)
    assert new["1/plot"]["box_mm"] == [5, 5, 40, 20]
    _check_origin_positions(old, new, changes)
    new["1/plot"]["contents_sha256"] = "different"
    with pytest.raises(ValueError, match="Origin"):
        _check_origin_positions(old, new, changes)


def test_evidence_layout_reorders_named_panels_and_reports_roles(tmp_path):
    src, dst = tmp_path / "source.pptx", tmp_path / "evidence.pptx"
    deck(src)
    op = {
        "slide": 1,
        "reflow": {
            "region_mm": [0, 40, 120, 90],
            "gap_mm": 3,
            "panels": [
                {"name": "cold"}, {"name": "hot"}, {"name": "cell"}
            ],
            "evidence_layout": {
                "columns": 2,
                "primary": ["cell"],
                "panels": [
                    {"id": "cold", "role": "characterization"},
                    {"id": "hot", "role": "performance"},
                    {"id": "cell", "role": "mechanism", "paired_with": ["hot"]},
                ],
            },
        },
    }
    report = patch_pptx(src, dst, [op])["changes"][0]
    assert [panel["name"] for panel in report["panels"]] == ["cell", "hot", "cold"]
    assert report["evidence_layout"]["preserves_all_panels"]
    assert report["evidence_layout"]["relations"] == [
        {"source": "cell", "target": "hot", "kind": "paired"}
    ]


def _labelled_deck(path):
    """Synthetic panels with mixed aspect ratios, mixed fonts and companion objects."""
    from pptx.util import Pt

    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    specs = [
        ("wide", 5, 20, 80, 30, 11, "Calibri"),
        ("tall", 90, 20, 30, 80, 9, "Times New Roman"),
        ("square", 125, 20, 40, 40, 10, "Arial"),
    ]
    for name, x, y, w, h, size, face in specs:
        shape = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Mm(x), Mm(y), Mm(w), Mm(h))
        shape.name = name
        paragraph = shape.text_frame.paragraphs[0]
        first = paragraph.add_run()
        first.text = name + " "
        first.font.size, first.font.name = Pt(size), face
        sub = paragraph.add_run()
        sub.text = "2"
        sub.font.size, sub.font.name = Pt(size), face
        sub._r.get_or_add_rPr().set("baseline", "-25000")
    labels = [
        ("wide_label", "a) Wide", [("Wide", 10, "Times New Roman")]),
        ("tall_label", "b) Tall", [("Tall", 9, "Calibri"), ("second line", 9, "Calibri")]),
        ("square_label", "c) Square", [("Square", 8, "Arial")]),
    ]
    for name, text, runs in labels:
        box = slide.shapes.add_textbox(Mm(5), Mm(12), Mm(30), Mm(5))
        box.name = name
        frame = box.text_frame
        frame.paragraphs[0].text = ""
        for index, (_, size, face) in enumerate(runs):
            paragraph = frame.paragraphs[0] if index == 0 else frame.add_paragraph()
            run = paragraph.add_run()
            run.text = text if index == 0 else runs[index][0]
            run.font.size, run.font.name = Pt(size), face
    legend = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Mm(5), Mm(150), Mm(35), Mm(12))
    legend.name = "legend"
    run = legend.text_frame.paragraphs[0].add_run()
    run.text = "Legend"
    run.font.size, run.font.name = Pt(7), "Calibri"
    prs.save(path)


def _run_faces(path):
    """Map each shape name to its (typeface, size, baseline) run tuples."""
    prs = Presentation(path)
    result = {}
    for shape in prs.slides[0].shapes:
        if not shape.has_text_frame:
            continue
        rows = []
        for run in shape._element.iter(A + "r"):
            props = run.find(A + "rPr")
            latin = props.find(A + "latin") if props is not None else None
            rows.append(
                (
                    run.findtext(A + "t", ""),
                    latin.get("typeface") if latin is not None else None,
                    props.get("sz") if props is not None else None,
                    props.get("baseline") if props is not None else None,
                )
            )
        result[shape.name] = rows
    return result


def test_reflow_unifies_panel_text_font_without_touching_sizes_or_fixed_text(tmp_path):
    src, dst, other = [tmp_path / name for name in ("src.pptx", "dst.pptx", "other.pptx")]
    _labelled_deck(src)
    before = _run_faces(src)
    op = {
        "slide": 1,
        "reflow": {
            "region_mm": [0, 5, 160, 100],
            "gap_mm": 3,
            "columns": 2,
            "relabel": True,
            "label_pt": 9,
            "text_font": "Arial",
            "print_width_mm": 170,
            "panels": [
                {"name": "wide", "label": "wide_label"},
                {"name": "tall", "label": "tall_label"},
                {"name": "square", "label": "square_label"},
            ],
        },
    }
    report = patch_pptx(src, dst, [op])["changes"][0]
    # 2 + 2 + 2 native runs and 1 + 2 + 1 label runs (two paragraphs).
    assert report["text_font"] == {"font": "Arial", "runs": 10}
    after = _run_faces(dst)
    for name in ("wide", "tall", "square", "wide_label", "tall_label", "square_label"):
        assert all(face == "Arial" for _, face, _, _ in after[name]), name
    # Both runs of a shape keep one common size; only geometry scaling applies.
    for name in ("wide", "tall", "square"):
        sizes = {row[2] for row in after[name]}
        assert len(sizes) == 1 and int(sizes.pop()) > 0, name
    # The superscript baseline survives the font unification.
    assert [row[3] for row in after["wide"]] == [None, "-25000"]
    assert [row[2] for row in after["tall_label"]] == ["900", "900"]
    assert after["tall_label"][1][0] == "second line"
    # Fixed objects keep their original font.
    assert after["legend"] == before["legend"]
    # An explicit label font wins over text_font; panel text still uses text_font.
    override = json.loads(json.dumps(op))
    override["reflow"]["font"] = "Times New Roman"
    second = patch_pptx(src, other, [override])["changes"][0]
    assert second["text_font"] == {"font": "Arial", "runs": 6}
    faces = _run_faces(other)
    assert faces["wide_label"][0][1] == "Times New Roman"
    assert faces["tall"][0][1] == "Arial"
    assert second["panels"][0]["label"]["font"] == "Times New Roman"
    for invalid in ("", 5):
        bad = json.loads(json.dumps(op))
        bad["reflow"]["text_font"] = invalid
        with pytest.raises(ValueError, match="Latin font"):
            patch_pptx(src, tmp_path / "bad.pptx", [bad])


def test_reflow_reports_print_legibility_limits(tmp_path):
    src, dst = tmp_path / "src.pptx", tmp_path / "dst.pptx"
    _labelled_deck(src)
    op = {
        "slide": 1,
        "reflow": {
            "region_mm": [0, 5, 160, 100],
            "gap_mm": 3,
            "columns": 2,
            "label_pt": 9,
            "print_width_mm": 170,
            "min_native_pt": 5.5,
            "panels": [
                {"name": "wide", "label": "wide_label"},
                {"name": "tall", "label": "tall_label"},
            ],
        },
    }
    report = patch_pptx(src, dst, [op])["changes"][0]
    # 9 pt labels shrink to ~6.02 pt at 170 mm; native text stays above 5.5 pt.
    for panel in report["panels"]:
        assert panel["print_estimate"]["label_pt"] == pytest.approx(6.02, abs=0.01)
        assert panel["print_estimate"]["native_pt"] >= 5.5
    narrow = json.loads(json.dumps(op))
    narrow["reflow"]["print_width_mm"] = 120
    with pytest.raises(ValueError, match="min_native_pt"):
        patch_pptx(src, tmp_path / "narrow.pptx", [narrow])


def test_publication_flow_ranks_multiple_candidates_for_mixed_aspect_ratios(tmp_path):
    src, dst = tmp_path / "src.pptx", tmp_path / "dst.pptx"
    _labelled_deck(src)
    op = {
        "slide": 1,
        "reflow": {
            "flow": "publication",
            "region_mm": [0, 5, 160, 100],
            "gap_mm": 3,
            "label_pt": 8,
            "print_width_mm": 170,
            "panels": [
                {"name": "wide", "label": "wide_label"},
                {"name": "tall", "label": "tall_label"},
                {"name": "square", "label": "square_label"},
            ],
        },
    }
    report = patch_pptx(src, dst, [op])["changes"][0]
    assert report["flow"] == "publication"
    publication = report["publication"]
    candidates = publication["candidates"]
    assert len(candidates) >= 4
    assert {(row["flow"], row["columns"]) for row in candidates} >= {
        ("balanced", 1),
        ("grid", 2),
        ("grid", 3),
    }
    scores = [row["score"] for row in candidates]
    assert scores == sorted(scores, reverse=True)
    assert publication["selected"] == candidates[0]
    assert report["columns"] == candidates[0]["columns"]
    for row in candidates:
        assert {"flow", "columns", "score", "coverage", "relative_min_area", "balance"} <= row.keys()
        assert 0 <= row["coverage"] <= 1 and 0 <= row["balance"] <= 1
    assert publication["print_width_mm"] == 170.0
    # The fixed legend below the region is never touched.
    assert inventory(dst)["legend"] == inventory(src)["legend"]


def test_shared_axis_alignment_registers_plot_areas_of_different_aspect_ratios(tmp_path):
    src, dst = tmp_path / "src.pptx", tmp_path / "dst.pptx"
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    frames = {
        "wide": [0.1, 0.12, 0.85, 0.8],
        "tall": [0.2, 0.08, 0.72, 0.84],
    }
    for name, x, y, w, h in [("wide", 5, 20, 90, 35), ("tall", 100, 20, 40, 80), ("square", 5, 70, 40, 40)]:
        slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Mm(x), Mm(y), Mm(w), Mm(h)).name = name
    prs.save(src)
    before = inventory(src)
    op = {
        "slide": 1,
        "reflow": {
            "flow": "publication",
            "region_mm": [0, 5, 160, 100],
            "gap_mm": 3,
            "columns": 2,
            "print_width_mm": 170,
            "panels": [{"name": "wide"}, {"name": "tall"}, {"name": "square"}],
            "evidence_layout": {
                "columns": 2,
                "preserve_order": True,
                "panels": [
                    {"id": "wide", "role": "performance", "shared_axis": "activity", "plot_frame": frames["wide"]},
                    {"id": "tall", "role": "control", "shared_axis": "activity", "plot_frame": frames["tall"]},
                    {"id": "square", "role": "mechanism", "weight": 1.1},
                ],
            },
        },
    }
    report = patch_pptx(src, dst, [op])["changes"][0]
    after = inventory(dst)
    placed = {panel["name"]: panel["members"][0]["after_emu"] for panel in report["panels"]}
    plots = {}
    for name, frame in frames.items():
        x, y, w, h = placed[name]
        plots[name] = (y + frame[1] * h, y + (frame[1] + frame[3]) * h)
    # Rows register plot tops and bottoms even though the panels differ in shape.
    assert plots["wide"][0] == pytest.approx(plots["tall"][0], abs=2)
    assert plots["wide"][1] == pytest.approx(plots["tall"][1], abs=2)
    assert placed["wide"][2] / placed["wide"][3] == pytest.approx(
        before["wide"]["bounds_emu"][2] / before["wide"]["bounds_emu"][3], rel=1e-3
    )
    assert placed["tall"][2] / placed["tall"][3] == pytest.approx(
        before["tall"]["bounds_emu"][2] / before["tall"]["bounds_emu"][3], rel=1e-3
    )
    # The unrelated mechanism panel is not stretched or aligned to the shared axis.
    assert placed["square"][2] == placed["square"][3]


def test_overlap_report_keeps_panel_members_together_and_flags_cross_panel_overlap():
    from figure_panels import EMU
    from figure_reflow import _overlaps

    mm = EMU
    moving = [
        {"name": "art", "panel": 0, "box": (0, 0, 100 * mm, 100 * mm)},
        {"name": "inset", "panel": 0, "box": (50 * mm, 50 * mm, 120 * mm, 120 * mm)},
        {"name": "key", "panel": 1, "box": (80 * mm, 60 * mm, 150 * mm, 90 * mm)},
        {"name": "label", "panel": 1, "box": (0, -20 * mm, 40 * mm, 10 * mm)},
    ]
    fixed = [("legend", (20 * mm, -30 * mm, 60 * mm, 20 * mm))]
    assert _overlaps(moving, fixed) == [
        {"fixed": "legend", "moved": "art"},
        {"fixed": "legend", "moved": "label"},
        {"first": "art", "second": "key", "kind": "moved_overlap", "area_mm2": 600.0},
        {"first": "art", "second": "label", "kind": "moved_overlap", "area_mm2": 400.0},
        {"first": "inset", "second": "key", "kind": "moved_overlap", "area_mm2": 1200.0},
    ]


def test_label_height_warning_and_multi_paragraph_label_formatting(tmp_path):
    from pptx.util import Pt

    src = tmp_path / "src.pptx"
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Mm(5), Mm(20), Mm(60), Mm(30)).name = "cell"
    label = slide.shapes.add_textbox(Mm(5), Mm(12), Mm(30), Mm(5))
    label.name = "cell_label"
    first = label.text_frame.paragraphs[0]
    run = first.add_run()
    run.text = "a) Cell"
    run.font.size, run.font.name = Pt(8), "Calibri"
    second = label.text_frame.add_paragraph()
    sub = second.add_run()
    sub.text = "O"
    sub.font.size, sub.font.name = Pt(8), "Calibri"
    sub._r.get_or_add_rPr().set("baseline", "-25000")
    prs.save(src)

    def run(label_pt, height):
        op = {
            "slide": 1,
            "reflow": {
                "region_mm": [0, 5, 100, 80],
                "gap_mm": 3,
                "relabel": True,
                "label_pt": label_pt,
                "label_height_mm": height,
                "text_font": "Arial",
                "panels": [{"name": "cell", "label": "cell_label"}],
            },
        }
        return patch_pptx(src, tmp_path / f"out-{label_pt}-{height}.pptx", [op])["changes"][0]

    crowded = run(12, 4.5)
    assert any("label_height_mm 4.5" in text for text in crowded["warnings"])
    assert crowded["panels"][0]["label"]["label_pt"] == 12
    # The title contains two explicit paragraphs, not a single line.
    assert run(8, 4.5)["reserved_label_height_mm"] >= 2 * 8 * 1.2 * 25.4 / 72
    assert run(12, 6)["reserved_label_height_mm"] >= 2 * 12 * 1.2 * 25.4 / 72
    assert "warnings" not in run(8, 16)
    faces = _run_faces(tmp_path / "out-12-4.5.pptx")["cell_label"]
    assert [(text, face, size) for text, face, size, _ in faces] == [
        ("a) Cell", "Arial", "1200"),
        ("O", "Arial", "1200"),
    ]
    assert faces[1][3] == "-25000"
