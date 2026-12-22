# SPDX-License-Identifier: MIT
import sys
from pathlib import Path

from pptx import Presentation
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
