# SPDX-License-Identifier: MIT
"""Word slot identity and image bytes are separate from package media membership."""
from copy import deepcopy
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys
from zipfile import ZipFile, ZIP_DEFLATED

from docx import Document
from lxml import etree as E
from PIL import Image
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from document_audit import audit
from manuscript_objects import compare
from office_pictures import A, PIC, R, W, WP
from scientific_ppt import main

MAIN, RELS = "word/document.xml", "word/_rels/document.xml.rels"


def files(folder, mode):
    src, dst = folder/"old.docx", folder/"new.docx"
    d = Document()
    for i, color in enumerate(("navy", "orange"), 1):
        buf = BytesIO(); Image.new("RGB", (32,20), color).save(buf, format="PNG"); buf.seek(0)
        d.add_picture(buf)._inline.docPr.set("name", "Plot")
        cap = d.add_paragraph("Figure S", style="Caption")
        fld = E.SubElement(cap._p, W+"fldSimple", {W+"instr": "SEQ Figure"})
        E.SubElement(E.SubElement(fld,W+"r"),W+"t").text = str(i)
        cap.add_run(". Independent specimen.")
    d.save(src)
    with ZipFile(src) as z: parts = {n: z.read(n) for n in z.namelist()}
    r = E.fromstring(parts[MAIN]); rels = E.fromstring(parts[RELS])
    one,two = r.iter(A+"blip"); rid = one.get(R+"embed"); other = two.get(R+"embed")
    rel = next(n for n in rels if n.get("Id")==rid); rel2 = next(n for n in rels if n.get("Id")==other)
    props = list(r.iter(WP+"docPr")); pic = next(one.iterancestors(W+"drawing")); p = next(pic.iterancestors(W+"p"))
    if mode in {"rebind","dpi","duplicate-id","alias-id","regenerated", "protected", "svg", "alternate", "group"}:
        one.set(R+"embed",other)
    if mode=="swap":
        left,right = rel.get("Target"),rel2.get("Target");rel.set("Target",right);rel2.set("Target",left)
    elif mode=="rid":
        one.set(R+"embed","newImageID");rel.set("Id","newImageID")
    elif mode=="duplicate-id": props[1].set("id"," +0001 ")
    elif mode=="alias-id": props[1].attrib.pop("id")
    elif mode=="regenerated": props[0].set("id","910")
    elif mode=="external": rel.set("TargetMode","External");rel.set("Target","https://example.invalid/no-fetch.png")
    elif mode=="extra-link": one.set(R+"link","unused")
    elif mode=="wrong-type": rel.set("Type",rel.get("Type").replace("/image","/chart"))
    elif mode=="missing-target": rel.set("Target","media/absent.png")
    elif mode=="broken-signature":parts["word/media/image1.png"]=b"not an image"
    elif mode=="svg" or mode=="dpi":
        e=E.SubElement(E.SubElement(one,A+"extLst"),A+"ext",uri="native")
        if mode=="svg":E.SubElement(e,"{http://schemas.microsoft.com/office/drawing/2016/SVG/main}svgBlip",{R+"embed":"rMissing"})
        else:E.SubElement(e,"{http://schemas.microsoft.com/office/drawing/2010/main}useLocalDpi",val="0")
    elif mode=="alternate":
        wrapper=E.Element("{http://schemas.openxmlformats.org/markup-compatibility/2006}AlternateContent")
        choice=E.SubElement(wrapper,"{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback")
        run=pic.getparent();p.replace(run,wrapper);choice.append(run)
    elif mode=="protected":
        # A complex field extends from the preceding paragraph across the shared picture paragraph.
        def marker(parent,value):
            run=E.SubElement(parent,W+"r");return E.SubElement(run,W+"fldChar",{W+"fldCharType":value})
        head=E.Element(W+"p");p.addprevious(head);marker(head,"begin")
        E.SubElement(E.SubElement(head,W+"r"),W+"instrText").text=" ADDIN ZOTERO_ITEM CSL_CITATION {} "
        marker(head,"separate");tail=E.Element(W+"p");p.addnext(tail);marker(tail,"end")
    elif mode=="moved":
        p2=next(two.iterancestors(W+"p"));run=pic.getparent();other_run=next(two.iterancestors(W+"r"))
        p.remove(run);p2.remove(other_run);p.append(other_run);p2.append(run)
    elif mode=="group":next(one.iterancestors(A+"graphicData")).set("uri","urn:group")
    elif mode in {"deleted","mixed-revisions"}:
        container=p
        if mode=="deleted":
            container=E.Element(W+"p");p.addprevious(container)
        deleted=E.SubElement(container,W+"del",{W+"id":"3",W+"author":"Test"})
        saved=deepcopy(pic.getparent());pr=next(saved.iter(WP+"docPr"));pr.set("id","800");deleted.append(saved)
    elif mode=="moved-paragraph":p.addprevious(E.Element(W+"p"))
    parts[MAIN]=E.tostring(r);parts[RELS]=E.tostring(rels)
    with ZipFile(dst,"w",ZIP_DEFLATED) as z:
        for n,data in parts.items():z.writestr(n,data)
    return src,dst


@pytest.mark.parametrize("mode,expected",[("rebind",1),("swap",2),("dpi",1),("rid",0),("moved-paragraph",0)])
def test_real_entry_reads_actual_picture_bytes_not_rid_or_name(tmp_path,capsys,mode,expected):
    a,b=files(tmp_path,mode);pins=[sha256(f.read_bytes()).hexdigest() for f in (a,b)]
    main(["--request","只比较两版 Word 补充材料，查看图文变化，不修改文档。","--source",str(a),"--source",str(b),"--execute","--brief"])
    wrapper=json.loads(capsys.readouterr().out);meta=wrapper["result"]["metadata"];r=meta["report"]
    assert wrapper["route"]=="document_comparison" and not meta["host_started"]
    assert r["media_part_changes"]==r["numbered_object_changes"]==r["unverified_picture_bindings"]==[]
    rows=r["picture_binding_changes"];assert len(rows)==expected
    for row in rows:
        assert row["kind"]=="different_saved_image_bytes" and row["name"]=="Plot"
        with ZipFile(a) as old,ZipFile(b) as new:
            for version,z in (("before",old),("after",new)):
                v=row[version];assert sha256(z.read(v["part"])).hexdigest()==v["sha256"]
        assert row["before"]["sha256"]!=row["after"]["sha256"]
    assert pins==[r["source_sha256"],r["revised_sha256"]]==[sha256(f.read_bytes()).hexdigest() for f in (a,b)]


@pytest.mark.parametrize("mode",["duplicate-id","alias-id","regenerated","external","extra-link","wrong-type",
                                 "missing-target","broken-signature","svg","alternate","protected","group","mixed-revisions"])
def test_uncertain_is_review_not_verified_replacement(tmp_path,mode):
    a,b=files(tmp_path,mode)
    q=audit({"word":{"before":a.name,"after":b.name}},root=tmp_path);r=q["checks"]["word"]
    assert r["unverified_picture_bindings"] and r["picture_binding_changes"]==[]
    assert any(i.get("reason")=="word_picture_binding_unverified" for i in q["review"])
    assert q["status"]=="review_required"


def test_reordering_and_deleted_history_not_confused_with_replacing_image_bytes(tmp_path):
    a,b=files(tmp_path,"moved");r=compare(a,b)
    assert [v["kind"] for v in r["picture_binding_changes"]]==["relative_order_of_retained_picture_slots"]
    a,b=files(tmp_path,"deleted");r=compare(a,b)
    assert r["picture_binding_changes"]==r["unverified_picture_bindings"]==[]
    assert r["tracked_revision_changes"]


def test_no_picture_report_for_text_only(tmp_path):
    p=tmp_path/"text.docx";Document().save(p);r=compare(p,p)
    assert "picture_binding_changes" not in r
