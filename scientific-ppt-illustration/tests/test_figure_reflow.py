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
