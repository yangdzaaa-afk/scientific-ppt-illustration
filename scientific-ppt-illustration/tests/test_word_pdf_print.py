# SPDX-License-Identifier: MIT
"""One Word occurrence / saved final PDF, not PNG DPI metadata or all-page compliance."""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches
from lxml import etree as E
from PIL import Image, ImageDraw
import pymupdf
import pytest

SKILL=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(SKILL/"scripts"))
from scientific_ppt import main, plan_request
from word_pdf_print import parameters, inspect
from paper_pdf_review import review

Q='只读检查最终 PDF，核对 Word 书签“图谱_A”所指图片的实际印刷尺寸和有效分辨率，标出低于 300 ppi 的情况，不修改文件。'
digest=lambda p:sha256(p.read_bytes()).hexdigest()


def fixture(d, *, mode="normal", ppi=300):
    png=BytesIO();im=Image.new("RGB",(300,150),"white");ImageDraw.Draw(im).line((0,10,260,140),fill="navy",width=7)
    im.save(png,"PNG",dpi=(72,72))
    word=d/"manuscript.docx";pdf=d/"final.pdf";doc=Document();par=doc.add_paragraph()
    mark=OxmlElement("w:bookmarkStart");mark.set(qn("w:name"),"图谱_A");mark.set(qn("w:id"),"15");par._p.append(mark)
    pic=par.add_run().add_picture(png,width=Inches(1),height=Inches(.5))
    end=OxmlElement("w:bookmarkEnd");end.set(qn("w:id"),"15");par._p.append(end)
    if mode=="crop":
        sr=E.SubElement(pic._inline.find(".//"+qn("pic:blipFill")),qn("a:srcRect"));sr.set("l","25000")
    doc.add_paragraph("Figure 1. Synthetic saved source.");doc.save(word)
    with pymupdf.open()as z:
        p=z.new_page();w=300*72/ppi;box=pymupdf.Rect(36,60,36+w,96)
        x=p.insert_image(box,stream=png.getvalue(),keep_proportion=False)
        if mode=="twice":z.new_page().insert_image(box,xref=x)
        if mode=="overlay":p.draw_rect((42,62,51,87),fill=(1,1,1),overlay=True)
        if mode=="clip":
            cx=next(n for n in p.get_contents()if b" Do" in z.xref_stream(n))
            z.update_stream(cx,b"q 36 0 31 2000 re W n "+z.xref_stream(cx)+b" Q")
        z.save(pdf)
    return word,pdf


@pytest.mark.parametrize("ppi,axes,changed",[(150,["x"],True),(299.96,["x"],False),(300,[],False),(300.04,[],False)])
def test_cli_measures_bound_raster_in_actual_pdf_at_unrounded_threshold(tmp_path,capsys,ppi,axes,changed):
    w,p=fixture(tmp_path,ppi=ppi);pins=[digest(w),digest(p)]
    plan=plan_request(Q,sources=[w,p]);assert plan["source_binding"]["parameters"]["bookmark"]=="图谱_A"
    main(["--request",Q,"--execute","--brief","--source",str(w),"--source",str(p)])
    r=json.loads(capsys.readouterr().out)["result"]["metadata"]["report"]
    assert r["below_threshold_axes"]==axes and r["physical_size_changed"]is changed
    assert r["effective_ppi"]==pytest.approx([ppi,300],abs=.0001)
    assert r["word_frame_mm"]==pytest.approx([25.4,12.7])
    assert r["pdf_image_axes_mm"]==pytest.approx([300/ppi*25.4,12.7],abs=.0001)
    assert r["evidence"]["content"]=="identical_rgb" and r["visible_appearance_certified"]is False
    assert [r["word"]["sha256"],r["source_sha256"]]==pins==[digest(w),digest(p)]
    assert set(tmp_path.iterdir())=={w,p}


@pytest.mark.parametrize("mode,why",[("twice","ambiguous_placement"),("crop","unverified_word_inline_frame_or_crop"),
                                     ("overlay","possible_later_overpaint"),("clip","placed_image_clipped")])
def test_uncertain_or_covered_figures_cannot_receive_a_threshold_pass(tmp_path,mode,why):
    w,p=fixture(tmp_path,mode=mode);rep=inspect(p,w,parameters(Q),{f:digest(f)for f in (w,p)})
    assert rep["status"]=="source_or_placement_unverified" and why in rep["evidence"]["issues"]
    assert "below_threshold_axes" not in rep


@pytest.mark.parametrize("q",[Q.replace("300 ppi","300 dpi"),Q.replace("300 ppi","0 ppi"),
    Q.replace("书签“图谱_A”","书签“甲”和书签“乙”"),Q.replace("不修改文件","把它修成 85 mm 宽"),
    Q.replace("低于 300 ppi","低于 300 或 600 ppi")])
def test_no_journal_guess_extra_action_or_silent_threshold_substitution(q):
    assert parameters(q).get("issue")


def test_documented_generic_review_compares_raw_ppi_even_when_display_label_rounds_up(tmp_path):
    w,p=fixture(tmp_path,ppi=299.96);r=review(p,word=w,figures={"图谱_A":{}},min_ppi=300)
    assert r["pages"][0]["images"][0]["ppi"]==[300,300]  # display label only
    assert any(n["issue"]=="image_resolution"for n in r["review"])
    assert "image_resolution" in r["figures"][0]["issues"]


def test_missing_word_occurrence_skips_pdf_pixel_scan(tmp_path,monkeypatch):
    import paper_pdf_review
    w,p=fixture(tmp_path)
    def forbidden(*a,**k):pytest.fail("no unrelated PDF raster inventory for an unproved Word target")
    monkeypatch.setattr(paper_pdf_review,"_image",forbidden)
    scope=dict(parameters(Q),bookmark="Absent")
    rep=inspect(p,w,scope,{f:digest(f)for f in (w,p)})
    assert rep["pages_inspected"]==rep["placements_inspected"]==0
    assert rep["status"]=="source_or_placement_unverified" and "effective_ppi" not in rep


def test_clip_parser_unavailable_is_not_a_pass(tmp_path,monkeypatch):
    w,p=fixture(tmp_path,mode="clip")
    monkeypatch.setitem(sys.modules,"pypdf",None)
    rep=inspect(p,w,parameters(Q),{f:digest(f)for f in (w,p)})
    assert "pdf_clip_scope_unverified" in rep["evidence"]["issues"]
    assert rep["status"]=="source_or_placement_unverified"
