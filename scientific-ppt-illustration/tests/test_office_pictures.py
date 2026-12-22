# SPDX-License-Identifier: MIT
import sys
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile

import pytest
from docx import Document
from docx.oxml import OxmlElement
from PIL import Image
from pptx import Presentation
from pptx.util import Mm

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from native_scripts import W
from office_pictures import locate
from office_text import edit_text


def make(tmp_path, ext):
    for color in ("green", "red", "blue"):
        Image.new("RGB", (60, 40), color).save(tmp_path / (color + ".png"))
    source = tmp_path / ("source" + ext)
    picture = str(tmp_path / "green.png")
    if ext == ".docx":
        doc = Document()
        doc.add_paragraph("Caption")
        for i in range(3):
            pic = doc.add_picture(picture)
            pic._inline.docPr.set("name", f"Sample{i}")
            if i == 1:
                run = pic._inline.getparent().getparent()
                start = OxmlElement("w:bookmarkStart")
                start.set(W + "id", "8")
                start.set(W + "name", "FigureB")
                end = OxmlElement("w:bookmarkEnd")
                end.set(W + "id", "8")
                run.addprevious(start)
                run.addnext(end)
        doc.save(source)
    else:
        prs = Presentation()
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        slide.shapes.add_textbox(Mm(3), Mm(5), Mm(35), Mm(15)).text = "Caption"
        for i in range(3):
            pic = slide.shapes.add_picture(
                picture, Mm(3 + 50 * i), Mm(30), width=Mm(43)
            )
            pic.name = f"Sample{i}"
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        slide.shapes.add_picture(picture, Mm(0), Mm(0)).name = "Sample1"
        prs.save(source)
    return source


def select(ext, i):
    return {"name": "Sample" + str(i), **({"slide": 1} if ext == ".pptx" else {})}


@pytest.mark.parametrize("ext", [".docx", ".pptx"])
def test_per_occurrence_shared_pictures(tmp_path, ext):
    source = make(tmp_path, ext)
    original = source.read_bytes()
    old = sha256((tmp_path / "green.png").read_bytes()).hexdigest()
    images = [
        dict(select(ext, 0), source="blue.png", expected_sha256=old, isolate=True),
        dict(select(ext, 1), source="red.png", expected_sha256=old, isolate=True),
    ]
    if ext == ".docx":
        del images[1]["name"]
        images[1]["bookmark"] = "FigureB"
    with pytest.raises(ValueError, match="picture reference"):
        edit_text(source, {"images": [dict(images[0], isolate=False)]})
    with pytest.raises(ValueError, match="unique"):
        other = dict(images[0], **select(ext, 1))
        edit_text(source, {"images": [images[1], other]})
    request = {
        "images": images,
        "replacements": [{"find": "Caption", "replace": "Author", "expected": 1}],
    }
    check = edit_text(source, request)
    assert len(check["images"]) == 2
    assert check["changed_parts"] == []
    out = tmp_path / ("new" + ext)
    actual = edit_text(source, request, out)
    assert actual["images"] == check["images"]
    assert source.read_bytes() == original
    with ZipFile(out) as z, ZipFile(source) as before:
        for i, color in enumerate(("blue", "red", "green")):
            part = locate(z, select(ext, i))[3]
            assert z.read(part) == (tmp_path / (color + ".png")).read_bytes()
        assert all(
            z.read(p) == before.read(p)
            for p in before.namelist()
            if p not in {*actual["changed_parts"], "docProps/core.xml"}
        )
        if ext == ".pptx":
            other = locate(z, {"slide": 2, "name": "Sample1"})[3]
            assert z.read(other) == (tmp_path / "green.png").read_bytes()
            slide = Presentation(out).slides[0]
            assert slide.shapes[0].text == "Author"
            assert slide.shapes[1].image.blob == (tmp_path / "blue.png").read_bytes()
        else:
            doc = Document(out)
            assert doc.paragraphs[0].text == "Author"
            assert len(doc.inline_shapes) == 3
    with pytest.raises(ValueError, match="fingerprint"):
        edit_text(out, {"images": [images[0]]})
    image = dict(
        images[0],
        expected_sha256=sha256((tmp_path / "blue.png").read_bytes()).hexdigest(),
        source="green.png",
    )
    report = edit_text(out, {"images": [image]}, tmp_path / ("final" + ext))
    assert len(report["changed_parts"]) == 1


def test_fit_shared_and_ambiguous_guard(tmp_path):
    src = make(tmp_path, ".pptx")
    Image.new("RGB", (40, 40), "purple").save(tmp_path / "new.png")
    image = {
        "slide": 1,
        "name": "Sample1",
        "source": "new.png",
        "fit": "contain",
        "isolate": True,
        "expected_sha256": sha256((tmp_path / "green.png").read_bytes()).hexdigest(),
    }
    out = tmp_path / "fit.pptx"
    edit_text(src, {"images": [image]}, out)
    slides = Presentation(out).slides
    assert slides[0].shapes[2].width == slides[0].shapes[2].height
    assert slides[0].shapes[1].width == Mm(43)
    assert slides[0].shapes[3].width == Mm(43)
    assert slides[1].shapes[0].image.blob == (tmp_path / "green.png").read_bytes()
    doc = Presentation(src)
    doc.slides[0].shapes[1].name = "Sample1"
    doc.save(tmp_path / "dup.pptx")
    with pytest.raises(ValueError, match="one existing"):
        edit_text(tmp_path / "dup.pptx", {"images": [image]}, tmp_path / "no.pptx")
    assert not (tmp_path / "no.pptx").exists()
