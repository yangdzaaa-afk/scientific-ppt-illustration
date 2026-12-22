# SPDX-License-Identifier: MIT
import sys
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.util import Pt
from pptx.util import Mm

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from edit_native import set_semantic_metadata
from presentation_compare import compare


def make_deck(path):
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    box = slide.shapes.add_textbox(Mm(10), Mm(10), Mm(40), Mm(10))
    box.name = "result_label"
    box.text = "Initial result"
    set_semantic_metadata(box, {"role": "result"})
    deck.save(path)


def test_compare_reports_native_shape_text_and_media_changes(tmp_path):
    source = tmp_path / "source.pptx"
    revised = tmp_path / "revised.pptx"
    make_deck(source)
    deck = Presentation(source)
    shape = deck.slides[0].shapes[0]
    shape.text = "Updated result"
    deck.slides.add_slide(deck.slide_layouts[6])
    deck.save(revised)
    report = compare(source, revised)
    assert report["slide_count"] == {"before": 1, "after": 2}
    assert report["slide_changes"]
    assert report["slide_changes"][0]["shapes"][0]["after"]["text"] == "Updated result"
    assert report["origin_changes"] == []
    assert "animation_changes" in report


def test_compare_detects_animation_timeline_part_changes(tmp_path):
    source = tmp_path / "source.pptx"
    revised = tmp_path / "revised.pptx"
    make_deck(source)
    from zipfile import ZipFile, ZIP_DEFLATED

    with ZipFile(source) as archive, ZipFile(revised, "w", ZIP_DEFLATED) as out:
        for info in archive.infolist():
            value = archive.read(info.filename)
            if info.filename == "ppt/slides/slide1.xml":
                value = value.replace(b"</p:sld>", b'<p:timing xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"/> </p:sld>')
            out.writestr(info, value)
    report = compare(source, revised)
    assert report["animation_changes"]


def test_compare_detects_fill_font_size_and_line_style_changes(tmp_path):
    source = tmp_path / "source.pptx"
    revised = tmp_path / "revised.pptx"
    make_deck(source)
    deck = Presentation(source)
    shape = deck.slides[0].shapes[0]
    run = shape.text_frame.paragraphs[0].runs[0]
    run.font.size = Pt(18)
    run.font.bold = True
    run.font.color.rgb = RGBColor(180, 56, 89)
    shape.fill.solid()
    shape.fill.fore_color.rgb = RGBColor(240, 220, 100)
    deck.save(revised)
    report = compare(source, revised)
    change = report["slide_changes"][0]["shapes"][0]
    assert change["before"]["style"] != change["after"]["style"]
    assert change["after"]["style"]["runs"][0]["size_pt"] == 18.0
    assert change["after"]["style"]["fill"]["rgb"] == "F0DC64"


def test_compare_detects_gradient_material_and_line_changes_inside_a_group(tmp_path):
    from pptx_primitives import Canvas, gradient, native3d
    from edit_native import N, patch_pptx

    canvas = Canvas()
    atom = canvas.ellipse("Atom",100,100,90,90,gradient([(0,"CC6655",100),(100,"FFFFFF",100)]))
    native3d(atom,depth=3,material="metal")
    canvas.group("Molecule",[atom])
    source, recolored, revised = (tmp_path / name for name in ("a.pptx","b.pptx","c.pptx"))
    canvas.save(source)
    patch_pptx(source,recolored,[{"slide":1,"name":"Atom","gradient_stops":[{"index":1,"rgb":"123456"}]}])
    deck = Presentation(recolored)
    cell = deck.slides[0].shapes[0].shapes[0]
    cell.line.width = Pt(1.5)
    cell._element.find("p:spPr/a:sp3d", N).set("prstMaterial","plastic")
    deck.save(revised)
    report = compare(source,revised)
    change, = report["slide_changes"][0]["shapes"]
    assert change["after"]["name"] == "Atom"
    before,after = (change[key]["style"] for key in ("before","after"))
    assert before["fill"]["sha256"] != after["fill"]["sha256"]
    assert after["material"] == "plastic"
    assert after["line"]["width_pt"] == 1.5
    assert not report["byte_identical"]
