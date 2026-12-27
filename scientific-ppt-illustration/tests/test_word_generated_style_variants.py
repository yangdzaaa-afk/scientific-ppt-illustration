# SPDX-License-Identifier: MIT
"""A formatter's new paragraph style must be usable by later revisions in both saved style variants."""
import json
from hashlib import sha256
from pathlib import Path
import sys
from zipfile import ZipFile

from docx import Document
from lxml import etree as E
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"scripts"))
from manuscript_format import apply_styles
from native_scripts import W
from scientific_ppt import run_request

MAIN = "word/document.xml"
STYLES = "word/styles.xml"
EFFECTS = "word/stylesWithEffects.xml"
RELS = "word/_rels/document.xml.rels"
JOURNAL = "把这篇论文按照 JACS 的投稿要求整理好，正文和 SI 一起检查。"
EDIT = '在 Word 正文中，用修订模式把“relaxation time”改为“relaxation interval”，其余不动。'
ACCEPT = '只接受 Word 中把“relaxation time”改为“relaxation interval”的这处文字修订。'


def digest(p):
    return sha256(p.read_bytes()).hexdigest()


def shape(node):
    # Prefix-neutral semantic comparison just for the tiny new style definitions.
    return (node.tag, sorted(node.attrib.items()), node.text, [shape(c) for c in node])


def assert_only_generated_style_definitions(src, dst, effects=EFFECTS):
    """Enforce old part protections, allowing only new matching style definitions in the alternate."""
    assert src.namelist() == dst.namelist()
    assert all(src.read(k) == dst.read(k) for k in src.namelist() if k not in {MAIN, STYLES, effects})
    by_id = lambda r: {s.get(W+"styleId"): s for s in r.findall(W+"style")}
    installed = []
    selected = None
    for part in (STYLES, effects):
        old, new = (E.fromstring(z.read(part)) for z in (src, dst))
        oldids, ids = by_id(old), by_id(new)
        extra = set(ids)-set(oldids)
        if selected is None:
            selected = extra
        assert extra == selected
        installed.append({i:shape(ids[i]) for i in extra})
        for i in extra:
            assert ids[i].get(W+"type") == "paragraph" and ids[i].find(W+"basedOn").get(W+"val") in oldids
            new.remove(ids[i])
        assert E.tostring(new, method="c14n", exclusive=True) == E.tostring(old, method="c14n", exclusive=True)
    assert installed[0] == installed[1]
    return selected


def seed(path, *, si=False):
    d = Document(); d.add_heading("Supporting information" if si else "Thin-film relaxation", 0)
    if si:
        d.add_paragraph("Acquisition settings in supporting information.")
    else:
        d.add_paragraph("Abstract: We describe a synthetic film.")
        d.add_heading("Results", 1)
        p=d.add_paragraph("The slow component reflects the ");p.add_run("relaxation time");p.add_run(" of the film.")
        p=d.add_paragraph("Normalized current ");p.add_run("j");p.add_run("ref").font.subscript=True
        p.add_run(" was 2 mA cm");p.add_run("−2").font.superscript=True
        p=d.add_paragraph("See Figure ");f=E.SubElement(p._p,W+"fldSimple",{W+"instr":" REF FigA "})
        E.SubElement(E.SubElement(f,W+"r"),W+"t").text="1"
    d.save(path);return path


def test_generated_journal_styles_allow_independent_followup_and_reject(tmp_path):
    main,si=seed(tmp_path/"main.docx"),seed(tmp_path/"SI.docx",si=True);initial=list(map(digest,(main,si)))
    bundle=tmp_path/"review";response=run_request(JOURNAL,sources=[main,si],destination=bundle)
    assert response["status"]=="succeeded"
    ready=bundle/"main.docx";r=json.loads((bundle/"journal-review.json").read_bytes())
    assert r["format"]["reversal_verified"] and r["format"]["revisions"]>0
    with ZipFile(main) as orig, ZipFile(ready) as output:
        ids=assert_only_generated_style_definitions(orig,output);assert ids
        root=E.fromstring(output.read(MAIN))
        p=next(n for n in root.iter(W+"p")if "relaxation time" in "".join(t.text or ""for t in n.iter(W+"t")))
        assert p.find(W+"pPr/"+W+"pStyle").get(W+"val") in ids
    original_candidate=digest(ready)
    tracked=tmp_path/"tracked.docx"
    assert run_request(EDIT,sources=[ready],destination=tracked)["status"]=="succeeded"
    for choose,dest in [(ACCEPT,tmp_path/"accepted.docx"),(ACCEPT.replace("接受","拒绝"),tmp_path/"rejected.docx")]:
        assert run_request(choose,sources=[tracked],destination=dest)["status"]=="succeeded"
        with ZipFile(ready)as a, ZipFile(dest) as b:
            assert all(a.read(n)==b.read(n)for n in a.namelist()if n not in (MAIN,"docProps/core.xml"))
            old,new=[E.fromstring(z.read(MAIN))for z in (a,b)]
            if "拒绝" in choose:assert E.tostring(old,method="c14n")==E.tostring(new,method="c14n")
            for tag in ("fldSimple","vertAlign"):
                assert [shape(n)for n in old.iter(W+tag)]==[shape(n)for n in new.iter(W+tag)]
    assert digest(ready)==original_candidate and initial==list(map(digest,(main,si))) and digest(bundle/"SI.docx")==digest(si)


def variant(path, mode):
    other="word/native-styles/registered.xml"
    out=path.parent/(mode+".docx")
    with ZipFile(path) as z, ZipFile(out,"w") as d:
        for info in z.infolist():
            key=info.filename; data=z.read(key)
            if key==EFFECTS and mode in ("missing-base","cycle","collision","effects-only"):
                root=E.fromstring(data);base=next(s for s in root.findall(W+"style") if s.get(W+"styleId")=="Normal")
                if mode=="missing-base":root.remove(base)
                elif mode=="cycle":E.SubElement(base,W+"basedOn",{W+"val":"Normal"})
                elif mode=="collision":
                    c=E.SubElement(root,W+"style",{W+"type":"paragraph",W+"styleId":"SPIbody1"})
                    E.SubElement(c,W+"name",{W+"val":"Preexisting metadata"})
                elif mode=="effects-only":
                    pr=base.find(W+"rPr")
                    if pr is None:pr=E.SubElement(base,W+"rPr")
                    E.SubElement(pr,"{http://schemas.microsoft.com/office/word/2010/wordml}textOutline")
                data=E.tostring(root)
            if key==RELS and mode in ("orphan","relocated","external","duplicate"):
                root=E.fromstring(data);rel=next(x for x in root if x.get("Type").endswith("/stylesWithEffects"))
                if mode=="orphan":root.remove(rel)
                elif mode=="relocated":rel.set("Target",other.removeprefix("word/"))
                elif mode=="duplicate":E.SubElement(root,rel.tag,{**rel.attrib,"Id":"rIdExtra"})
                else:rel.set("TargetMode","External");rel.set("Target","https://example.invalid/styles.xml")
                data=E.tostring(root)
            if key=="[Content_Types].xml" and mode in ("relocated","type"):
                root=E.fromstring(data);entry=next(x for x in root if x.get("PartName")=="/"+EFFECTS)
                if mode=="relocated":E.SubElement(root,entry.tag,{**entry.attrib,"PartName":"/"+other})
                else:entry.set("ContentType","application/xml")
                data=E.tostring(root)
            d.writestr(info,data)
            if key==EFFECTS and mode=="relocated":d.writestr(other,data)
    return out, other if mode=="relocated" else EFFECTS


SPEC={"name":"Lab spacing","roles":{"body":{"line_spacing":2}}}
@pytest.mark.parametrize("mode",["relocated","collision","effects-only","orphan"])
def test_owns_only_connected_styles_and_never_replaces_existing_records(tmp_path,mode):
    src,part=variant(seed(tmp_path/"original.docx"),mode);prior=digest(src);dst=tmp_path/"result.docx"
    report=apply_styles(src,None,dst,profile=SPEC);assert report["reversal_verified"] and digest(src)==prior
    with ZipFile(src)as a,ZipFile(dst)as b:
        if mode=="orphan":
            assert a.read(EFFECTS)==b.read(EFFECTS)
        else:
            installed=assert_only_generated_style_definitions(a,b,part);assert installed
            if mode=="collision":assert "SPIbody1" not in installed
            if mode=="relocated":assert a.read(EFFECTS)==b.read(EFFECTS)


@pytest.mark.parametrize("mode",["external","duplicate","missing-base","cycle","type"])
def test_no_write_when_saved_effects_base_is_unproved(tmp_path,mode):
    src,_=variant(seed(tmp_path/"original.docx"),mode);dst=tmp_path/"not-written.docx";h=digest(src)
    with pytest.raises((ValueError,KeyError)):apply_styles(src,None,dst,profile=SPEC)
    assert digest(src)==h and not dst.exists()
