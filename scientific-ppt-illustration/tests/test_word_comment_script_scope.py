# SPDX-License-Identifier: MIT
"""The visible author-quoted note identifies the allowed body range; w:t alone is insufficient."""
import json
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import sys
from zipfile import ZipFile

from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from lxml import etree as E
import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from native_scripts import W
from scientific_ppt import main,run_request

EDIT="在 Word 正文中用修订模式把“arrival time”改为“arrival interval”，仅限批注“{}”。"
DECIDE="只{} Word 中把“arrival time”改为“arrival interval”的这处文字修订，仅限批注“{}”。"
NOTE="Review CO₂"
def el(tag,text=None,**attrs):
    n=OxmlElement(tag)
    for k,v in attrs.items():n.set(qn("w:"+k),v)
    if text is not None:n.text=text
    return n

def make(root,case="native"):
    f=root/"author.docx";d=Document()
    d.add_heading("Timing report",0)
    p=d.add_paragraph("Reference specimen: ");r=p.add_run("arrival time")
    d.add_comment(r,text="Another reviewer note",author="Reviewer A")
    p=d.add_paragraph("Target specimen: ");r=p.add_run("arrival time");r.italic=True
    c=d.add_comment(r,text="Review CO",author="Reviewer B")
    base=d.styles.add_style("ReviewLevel",WD_STYLE_TYPE.CHARACTER)
    base.font.subscript=True
    alt=d.styles.add_style("ScientificReview",WD_STYLE_TYPE.CHARACTER);alt.base_style=base
    digit=c.paragraphs[0].add_run("2",style=alt)
    if case=="direct":digit.font.subscript=True;digit.style=None
    if case=="sup":base.font.superscript=True
    if case=="override":digit._r.get_or_add_rPr().append(el("w:vertAlign",val="baseline"))
    if case=="hidden":base.font.hidden=True
    if case=="paragraph-hidden":
        st=d.styles.add_style("SilentReviewer",WD_STYLE_TYPE.PARAGRAPH);st.font.hidden=True;c.paragraphs[0].style=st
    if case=="position":base.element.find(W+"rPr").append(el("w:position",val="3"))
    if case=="double":digit.text="₂"
    if case=="markup":c.paragraphs[0].runs[-2].text="Review CO_{";digit.text="2}";digit.style=None
    if case in ("duplicate","near-hidden","near-ordinary"):
        p=d.add_paragraph("Third specimen: ");r=p.add_run("arrival time")
        c=d.add_comment(r,text="Review CO",author="Reviewer C");p=c.paragraphs[0]
        if case.startswith("near-"):
            x=p.add_run("extra")
            if case=="near-hidden":
                hs=d.styles.add_style("PriorInvisible",WD_STYLE_TYPE.CHARACTER);hs.font.hidden=True;x.style=hs
        p.add_run("₂")
    p=d.add_paragraph("Unchanged reference: ");p._p.append(el("w:bookmarkStart",id="93",name="SourceID"));p.add_run("Table 1");p._p.append(el("w:bookmarkEnd",id="93"));p.add_run(" / ")
    field=el("w:fldSimple",instr=" REF SourceID \\h ");r=el("w:r");r.append(el("w:t","Table 1"));field.append(r);p._p.append(field)
    d.add_paragraph("Zotero-managed citation: ")
    p=d.paragraphs[-1]
    for tag,txt in [("fldChar","begin"),("instrText",' ADDIN ZOTERO_ITEM CSL_CITATION {"citationID":"protected"} '),("fldChar","separate"),("t","[1]"),("fldChar","end")]:
        r=el("w:r");r.append(el("w:"+tag,fldCharType=txt) if tag=="fldChar" else el("w:"+tag,txt));p._p.append(r)
    eq=el("m:oMath");power=el("m:sSup")
    for tag,txt in [("m:e","x"),("m:sup","2")]:
        a=el(tag);rr=el("m:r");rr.append(el("m:t",txt));a.append(rr);power.append(a)
    eq.append(power);d.add_paragraph("Author equation: ")._p.append(eq)
    t=d.add_table(rows=1,cols=1);p=t.cell(0,0).paragraphs[0];p.add_run("CO");p.add_run("2").font.subscript=True
    d.save(f)
    with ZipFile(f) as z:items=[(i,z.read(i)) for i in z.infolist()]
    parts={i.filename:data for i,data in items}
    mainstyles=E.fromstring(parts["word/styles.xml"]);effects=E.fromstring(parts["word/stylesWithEffects.xml"])
    for key in ["ReviewLevel","ScientificReview","PriorInvisible","SilentReviewer"]:
        src=mainstyles.find(W+"style[@"+W+"styleId='"+key+"']")
        if src is None or (key=="ScientificReview" and case=="missing-variant"):continue
        cp=deepcopy(src)
        if key=="ReviewLevel" and case=="disagree":cp.find(W+'rPr/'+W+'vertAlign').set(W+'val','superscript')
        effects.append(cp)
    with ZipFile(f,"w") as z:
        for i,data in items:z.writestr(i,E.tostring(effects) if i.filename=="word/stylesWithEffects.xml" else data)
    return f

def parts(path):
    with ZipFile(path) as z:return {n:z.read(n) for n in z.namelist()}
def canon(n):return E.tostring(n,method="c14n",exclusive=True)

@pytest.mark.parametrize("case,quote,ok",[
    ("native",NOTE,True),("native","Review CO2",False),("native","Review CO²",False),("native","Review CO_{2}",False),
    ("direct",NOTE,True),("sup","Review CO²",True),("sup",NOTE,False),("override","Review CO2",True),
    ("paragraph-hidden",NOTE,False),("hidden","Review CO2",False),("hidden",NOTE,False),("position",NOTE,False),("double",NOTE,False),
    ("missing-variant",NOTE,False),("disagree",NOTE,False),("duplicate",NOTE,False),
    ("near-hidden",NOTE,False),("near-ordinary",NOTE,True),("markup","Review CO_{2}",True),("markup",NOTE,False)])
def test_visible_literal_is_only_used_if_unambiguous(tmp_path,case,quote,ok):
    src=make(tmp_path,case);dst=tmp_path/"candidate.docx";h=sha256(src.read_bytes()).digest()
    state=run_request(EDIT.format(quote),sources=[src],destination=dst)
    assert (state["status"],dst.exists())==(("succeeded",True) if ok else ("needs_input",False))
    assert sha256(src.read_bytes()).digest()==h

def test_actual_public_cli_and_reopened_scoped_accept_reject_keep_native_objects(tmp_path,capsys):
    src=make(tmp_path);orig=parts(src);target=tmp_path/"proposed.docx"
    main(["--request",EDIT.format(NOTE),"--source",str(src),"--brief"])
    b=json.loads(capsys.readouterr().out)["source_binding"]
    assert b["parameters"]["comment_id"]=="1" and b["parameters"]["comment_text"]==NOTE
    main(["--request",EDIT.format(NOTE),"--source",str(src),"--brief","--execute","--output",str(target)])
    assert json.loads(capsys.readouterr().out)["status"]=="succeeded"
    proposed=parts(target);rt=E.fromstring(proposed["word/document.xml"])
    ins=next(rt.iter(W+"ins"));dele=next(rt.iter(W+"del"));assert list(rt.iter(W+"ins"))==[ins] and dele.getnext() is ins
    parent=ins.getparent();start=parent.find(W+"commentRangeStart");end=parent.find(W+"commentRangeEnd")
    assert start.get(W+"id")==end.get(W+"id")=="1" and start.getnext() is dele and ins.getnext() is end
    for action,term in [("接受","arrival interval"),("拒绝","arrival time")]:
        out=tmp_path/(action+".docx");r=run_request(DECIDE.format(action,NOTE),sources=[target],destination=out)
        assert r["status"]=="succeeded"
        saved=parts(out);root=E.fromstring(saved["word/document.xml"]);old=E.fromstring(orig["word/document.xml"])
        assert {k for k in orig if saved[k]!=orig[k]}<={"word/document.xml","docProps/core.xml"} and orig.keys()==saved.keys()
        assert {k for k in orig if proposed[k]!=orig[k]}<={"word/document.xml","docProps/core.xml"}
        body=root.find(W+"body");before=old.find(W+"body")
        assert all(canon(x)==canon(y) for pos,(x,y) in enumerate(zip(body,before,strict=True)) if pos!=2)
        assert "".join(t.text or "" for t in body[2].iter(W+"t"))=="Target specimen: "+term
        if action=="拒绝":assert canon(root)==canon(old)
        assert parts(src)==orig and parts(target)==proposed
