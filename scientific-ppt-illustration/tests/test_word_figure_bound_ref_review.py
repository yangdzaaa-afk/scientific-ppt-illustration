# SPDX-License-Identifier: MIT
"""A numbered Word image edit must not pass a proven contradiction in its own bookmarked REF."""
from hashlib import sha256
from pathlib import Path
import sys
from zipfile import ZipFile

from docx import Document
from docx.oxml import OxmlElement
from docx.shared import Mm
from lxml import etree
from PIL import Image
from pptx import Presentation
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
from figure_sync import bindings
from native_scripts import W
from office_pictures import locate
from scientific_ppt import run_request
from test_word_figure_image_entry import field
from word_ref_audit import inspect_local_refs

REQUEST = "把正文图 2 换成这张新图，保留图注和交叉引用"
AUDIT = "按 JACS Communication 投稿要求只读检查正文和 SI 的图注、REF 域与书签。"


def caption(doc, prefix, number, mark):
    p=doc.add_paragraph(style="Caption");p.add_run("Figure "+prefix)
    n=OxmlElement("w:bookmarkStart");n.set(W+"id",str(number));n.set(W+"name",mark);p._p.append(n)
    field(p,rf" SEQ Figure \r {number} \* ARABIC ",str(number))
    n=OxmlElement("w:bookmarkEnd");n.set(W+"id",str(number));p._p.append(n)
    p.add_run(". Optical response.")


def sources(root, case, complex):
    old, new=root/"old.png",root/"new.png"
    for p,c in [(old,"#17516F"),(new,"#985419")]:Image.new("RGB",(240,100),c).save(p)
    for name,prefix in [("main",""),("SI","S")]:
        doc=Document();doc.add_paragraph("Synthetic optical time series, "+name)
        before="Figure "+prefix;code=r" REF Signal \h ";cached="2";dirty=False
        if name=="main":
            if case=="kind":before="Table "
            if case=="series":before="Figure S"
            if case=="dirty":dirty=True
            if case in ("page","page-dirty"):before="page ";code=r" PAGEREF Signal \h ";cached="6";dirty=case=="page-dirty"
            if case=="contextual":before="figure ";code=r" REF Signal \p ";cached="below"
            if case=="stale":cached="1"
        elif case in ("si-conflict","si-companion"):before="Table S"
        p=doc.add_paragraph("See "+before);field(p,code,cached,complex=complex,dirty=dirty);p.add_run(".")
        if name=="main" and case in ("locked","unknown"):
            n=next(p._p.iter(W+"fldChar" if complex else W+"fldSimple"))
            n.set(W+("fldLock" if case=="locked" else "dirty"),"true" if case=="locked" else "unknown")
        doc.add_picture(str(old),width=Mm(60))._inline.docPr.set("name","Archived copy");doc.add_paragraph("Target figure:")
        doc.add_picture(str(old),width=Mm(80))._inline.docPr.set("name","Trace");caption(doc,prefix,2,"Signal")
        if name=="main" and case=="other":
            doc.add_paragraph("Another record.");caption(doc,"",7,"Control")
            field(doc.add_paragraph("See Table ")," REF Control ","7",complex=complex)
        doc.save(root/(name+".docx"))
    return root/"main.docx",root/"SI.docx",old,new


@pytest.mark.parametrize("case,expected_ref,expected_ok", [
    ("kind","caption_kind_mismatch",False),("series","caption_series_mismatch",False),
    ("dirty","cache_marked_dirty",False),("unknown","unrecognized_field_flag",False),
    ("page-dirty","local_target_cache_unverified",False),("stale","stale_cache",False),
    ("clean","saved_text_matches",True),("locked","saved_text_matches",True),
    ("other","saved_text_matches",True),("si-companion","saved_text_matches",True),
    ("page","local_target_cache_unverified",True),("contextual","local_target_cache_unverified",True),
    ("si-conflict","caption_kind_mismatch",False),
])
@pytest.mark.parametrize("complex",[False,True])
def test_existing_readonly_evidence_matches_targeted_edit(tmp_path,case,expected_ref,expected_ok,complex):
    m,s,old,new=sources(tmp_path,case,complex);target=s if case=="si-conflict" else m
    loc=tmp_path/"candidate.docx";pins=[p.read_bytes()for p in (m,s,old,new)]
    st=run_request(AUDIT,sources=[m,s]);r=st["artifacts"]["result_1"]["metadata"]["report"]
    assert st["status"]=="succeeded"
    part=r if target==m else r["companion"];refs=part["native_word_references"]
    assert next(x for x in refs["fields"]if x["bookmark"]=="Signal")["status"]==expected_ref
    if case=="other":assert refs["counts"]["caption_kind_mismatch"]==1
    if case=="si-companion":assert r["companion"]["native_word_references"]["counts"]["caption_kind_mismatch"]==1
    q=REQUEST if target==m else "把 SI 中的 Figure S2 换成这张新图，保留图注和交叉引用"
    out=run_request(q,sources=[s,new,m],destination=loc)
    assert (out["status"]=="succeeded")==expected_ok and loc.exists()==expected_ok
    assert [p.read_bytes()for p in (m,s,old,new)]==pins
    if expected_ok:
        with ZipFile(loc) as z:
            for label,img in [("Trace",new),("Archived copy",old)]:
                _,_,_,part=locate(z,{"name":label});assert z.read(part)==img.read_bytes()
            after=inspect_local_refs(etree.fromstring(z.read("word/document.xml")))
            assert after["fields"]==refs["fields"]


@pytest.mark.parametrize("case",["kind","clean"])
def test_preexisting_saved_ppt_to_word_preflight_uses_same_boundary(tmp_path,case):
    m,_,_,new=sources(tmp_path,case,True)
    deck=Presentation();sl=deck.slides.add_slide(deck.slide_layouts[6]);sl.name="Figure 2";sl.shapes.add_picture(str(new),0,0)
    ppt=tmp_path/"named.pptx";deck.save(ppt);before=[sha256(p.read_bytes()).digest() for p in (m,ppt)]
    if case=="kind":
        with pytest.raises(ValueError,match="caption_kind_mismatch"):bindings(m,ppt,["Figure 2"])
    else:assert bindings(m,ppt,["Figure 2"])[0]["drawing"]=="Trace"
    assert [sha256(p.read_bytes()).digest() for p in (m,ppt)]==before
