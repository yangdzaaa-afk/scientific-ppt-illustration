# SPDX-License-Identifier: MIT
from pathlib import Path
import sys
from zipfile import ZipFile

import pytest
from PIL import Image, ImageDraw, ImageFont
from docx import Document
from docx.shared import Inches
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Pt

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"scripts"))
import figure_sync as sync


def sample(folder):
    doc = Document()
    deck = Presentation()
    labels = ["Scheme 1", "Figure 1"]
    for i, label in enumerate(labels):
        img = Image.new("RGB", (2000,1500), "white")
        pen = ImageDraw.Draw(img)
        font = ImageFont.load_default(size=65)
        pen.text((100,120), label, fill="black", font=font)
        if i:
            pen.text((100,300), "(111)   (200)   (220)", fill="black", font=font)
            pen.ellipse((1200,320,1420,540), outline="navy", width=8)
            pen.line((1420,430,1550,430), fill="navy", width=6)
            pen.rectangle((1550,250,1900,610), outline="navy", width=8)
        old = folder / f"in-{i}.png"
        img.save(old)
        doc.add_paragraph("Synthetic test only")
        picture = doc.add_picture(str(old), width=Inches(4))
        crop = OxmlElement("a:srcRect")
        crop.set("l", "1000")
        picture._inline.graphic.graphicData.pic.blipFill.insert(1, crop)
        doc.add_paragraph(label+". Synthetic material.", style="Caption")
        slide = deck.slides.add_slide(deck.slide_layouts[6])
        slide.name = label
        slide.shapes.add_picture(str(old), 0, 0, deck.slide_width, deck.slide_height)
        slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Pt(55), Pt(380), Pt(180), Pt(50)).text = "Updated " + label
    p = doc.add_paragraph()
    field = OxmlElement("w:fldSimple")
    field.set(qn("w:instr"), " REF test ")
    p._p.append(field)
    p._p.append(OxmlElement("m:oMath"))
    d, f = folder/"main.docx", folder/"figures.pptx"
    doc.save(d)
    deck.save(f)
    return d, f, labels, folder/"review"


def test_review_and_frozen_candidate(tmp_path, monkeypatch):
    args = sample(tmp_path)
    d, f, labels, folder = args
    def render(deck, out, *, page_widths):
        assert page_widths == {1: 2000, 2: 2000}
        out.mkdir()
        for i in (1,2):
            Image.new("RGB", (2000,1500), "blue").save(out/f"page-{i}.png", dpi=(180,180))
        return dict(source_sha256=sync.digest(deck), visual_export="pass")
    monkeypatch.setattr(sync, "review", render)
    review = sync.prepare(*args, [[0,0,.5,.5]])
    assert "dpi" not in Image.open(folder/"slides/page-1.png").info
    assert review["visual_status"] == "unconfirmed"
    assert (folder/"old-2-roi-1.png").is_file()
    approval = review["review_sha256"]
    with pytest.raises(ValueError):
        sync.candidate(*args, "wrong")
    with pytest.raises(ValueError):
        sync.candidate(d,f,labels[::-1],folder,approval)
    original = f.read_bytes()
    f.write_bytes(original+b"changed")
    with pytest.raises(ValueError):
        sync.candidate(*args,approval)
    f.write_bytes(original)
    assert not (folder/"candidate.docx").exists()
    result = sync.candidate(*args,approval)
    with ZipFile(d) as src, ZipFile(result["candidate"]) as dst:
        assert src.read("word/document.xml") == dst.read("word/document.xml")
    with pytest.raises(ValueError):
        sync.candidate(*args,approval)


def test_fail_ambiguous_or_partial(tmp_path):
    d,f,labels,_ = sample(tmp_path)
    for invalid in [["Figure 1a"], ["Fig. 1", "Figure 1"], ["Scheme 2"]]:
        with pytest.raises(ValueError):
            sync.bindings(d,f,invalid)
    deck = Presentation(f)
    deck.slides[0].name = "Fig. 1"
    deck.save(f)
    with pytest.raises(ValueError):
        sync.bindings(d,f,["Figure 1"])


@pytest.mark.parametrize("width,blocked", [(1989,True),(1990,False),(2000,False),(2010,False),(2011,True)])
def test_upfront_and_word_writer_have_same_half_percent_boundary(tmp_path,width,blocked):
    from office_text import aspect_mismatch
    old = (2000,1500)
    size = (width,1500)
    assert aspect_mismatch(old,size) == blocked
    assert aspect_mismatch(old,(1000,750)) is False
    d,f,labels,folder = sample(tmp_path)
    row = sync.bindings(d,f,labels)[0]
    row["size"] = old
    replacement=tmp_path/"new.png"
    Image.new("RGB",size,"navy").save(replacement,dpi=(width/20,75))
    spec=dict(name=row["drawing"],source=str(replacement),expected_sha256=row["original_image_sha256"])
    if blocked:
        with pytest.raises(ValueError,match="Scheme 1"):
            sync.check_aspects([row],[size])
        with pytest.raises(ValueError,match="aspect changed"):
            sync.edit_text(d,{"images":[spec]})
    else:
        sync.check_aspects([row],[size])
        sync.edit_text(d,{"images":[spec]})


def test_mismatches_listed_before_host_and_no_approval(tmp_path, monkeypatch):
    d,f,labels,folder = sample(tmp_path)
    deck = Presentation(f)
    deck.slide_width = Pt(960)
    deck.slide_height = Pt(540)
    deck.save(f)
    monkeypatch.setattr(sync,"review",lambda *a,**kw: pytest.fail("do not launch PowerPoint"))
    with pytest.raises(ValueError) as caught:
        sync.prepare(d,f,labels,folder,[])
    msg = str(caught.value)
    assert all(k in msg for k in ("Scheme 1","Figure 1","33.33%","2000×1125","不自动拉伸或裁剪"))
    assert not folder.exists()


def test_export_guard_precedes_dpi_and_receipt(tmp_path,monkeypatch):
    args=sample(tmp_path)
    def render(deck,out,*,page_widths):
        out.mkdir()
        for i,h in [(1,1125),(2,1500)]:
            Image.new("RGB",(2000,h),"blue").save(out/f"page-{i}.png")
        return dict(source_sha256=sync.digest(deck),visual_export="pass")
    monkeypatch.setattr(sync,"review",render)
    with pytest.raises(ValueError,match="Scheme 1.*单独审阅比例相符的 Figure 1"):
        sync.prepare(*args,[])
    assert not (args[-1]/"review.json").exists()
    assert not (args[-1]/"candidate.docx").exists()
