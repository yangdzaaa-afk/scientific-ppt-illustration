# SPDX-License-Identifier: MIT
"""A caption number, still-correct EMF, or unrelated matching graph isn't the Word editable copy."""
from io import BytesIO
from pathlib import Path
import sys
from zipfile import ZIP_DEFLATED, ZipFile

from docx import Document
from lxml import etree as E
import pytest

SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL / "scripts"))
from manuscript_review import evaluate
from origin_package import R, scan
from manuscript_semantics import OFFICE as O, VML as V, W

DECK = SKILL.parent / "docs/gallery/output/xas/figure.pptx"
MAIN = "word/document.xml"
RELS = "word/_rels/document.xml.rels"
CT = "{http://schemas.openxmlformats.org/package/2006/content-types}"


def source(folder, mode):
    doc = Document()
    doc.add_paragraph()
    buf = BytesIO()
    doc.save(buf)
    with ZipFile(buf) as z:
        files = {p: z.read(p) for p in z.namelist()}
    root = E.fromstring(files[MAIN])
    ct = E.fromstring(files["[Content_Types].xml"])
    rels = E.fromstring(files[RELS])
    for ext, mime in (("emf", "image/x-emf"), ("bin", "application/vnd.openxmlformats-officedocument.oleObject")):
        E.SubElement(ct, CT+"Default", Extension=ext, ContentType=mime)
    p = root.find(W+"body/"+W+"p")
    E.SubElement(p, W+"bookmarkStart", {W+"id": "1", W+"name": "Figure1"})
    fld = E.SubElement(p, W+"fldSimple", {W+"instr": " SEQ Figure "})
    E.SubElement(E.SubElement(fld, W+"r"), W+"t").text = "1"
    if mode.startswith("separate"):
        E.SubElement(p, W+"bookmarkEnd", {W+"id": "1"})
        E.SubElement(p, W+"bookmarkStart", {W+"id": "2", W+"name": "Chart"})
    xas = scan(DECK)
    with ZipFile(DECK) as z:
        for i, name in enumerate(("xanes", "edge"), 1):
            row = xas["1/"+name]
            for role, rid, target, typ in (("ole", "Ole", f"embeddings/plot{i}.bin", "oleObject"),
                                           ("emf", "Plot", f"media/plot{i}.emf", "image")):
                files["word/"+target] = z.read(row[role])
                rel = E.SubElement(rels, rels.tag.removesuffix("Relationships")+"Relationship",
                                   Id=rid+str(i), Type=R[1:-1]+"/"+typ, Target=target)
                if mode == "external" and i == 1 and role == "ole":
                    rel.set("TargetMode", "External")
                    rel.set("Target", "https://example.invalid/not-followed")
            if i == 2 and mode != "two":
                continue
            if mode == "removed":
                continue
            run = E.SubElement(p, W+"r")
            if mode == "tracked":
                p.remove(run)
                E.SubElement(p, W+"ins", {W+"id":"8", W+"author":"synthetic"}).append(run)
            obj = E.SubElement(run, W+"object")
            sid = "_x0000_i"+str(i+1000)
            shape = E.SubElement(obj, V+"shape", id=sid)
            E.SubElement(shape, V+"imagedata", {R+"id":"Plot2" if mode == "preview" else "Plot"+str(i)})
            E.SubElement(obj, O+"OLEObject", {"Type":"Embed", "ProgID":"Origin95.Graph",
                "ShapeID": sid if mode != "wrong_shape" else "another",
                R+"id": "Ole2" if mode in {"project","separate_wrong"} else "Ole"+str(i)})
    E.SubElement(p, W+"bookmarkEnd", {W+"id": "2" if mode.startswith("separate") else "1"})
    files[MAIN], files[RELS], files["[Content_Types].xml"] = map(E.tostring, (root, rels, ct))
    if mode == "broken":
        files["word/embeddings/plot1.bin"] = b"not an Origin compound storage"
    with ZipFile(folder/"figure.docx", "w", ZIP_DEFLATED) as z:
        for part, data in files.items():
            z.writestr(part, data)
    return {"sources":{"data":str(DECK)}, "documents":{"m":{"source":"figure.docx"}},
            "objects":{"x":{"inputs":["data"], "origin":{"deck":str(DECK),"panel":"1/xanes"},
                            "word":{"document":"m","bookmark":"Figure1"}}}}


@pytest.mark.parametrize("mode,status,contents,preview", [
    ("normal","saved_contents_match",True,"same"),
    ("project","different_saved_copy_or_preview",False,"same"),
    ("preview","different_saved_copy_or_preview",True,"different"),
    ("two","unverified",None,None), ("wrong_shape","unverified",None,None),
    ("external","unverified",None,None), ("tracked","unverified",None,None),
    ("broken","unverified",None,None),
])
def test_project_and_display_are_independent(tmp_path, mode, status, contents, preview):
    config = source(tmp_path, mode)
    original = (tmp_path/"figure.docx").read_bytes()
    row = evaluate(config, root=tmp_path)["objects"]["x"]
    copy = row["word"]["origin_copy"]
    assert copy["status"] == status and copy.get("contents_equal") is contents
    assert copy.get("emf_comparison") == preview
    assert row["requires_review"] == (status != "saved_contents_match")
    assert (tmp_path/"figure.docx").read_bytes() == original


def test_caption_only_does_not_search_elsewhere_or_silently_lose_a_proven_copy(tmp_path):
    config = source(tmp_path, "normal")
    previous = evaluate(config, root=tmp_path)
    config = source(tmp_path, "separate_wrong")
    ordinary = evaluate(config, root=tmp_path)
    assert "origin_copy" not in ordinary["objects"]["x"]["word"]
    assert evaluate(config, root=tmp_path, previous=previous)["objects"]["x"]["requires_review"]
    config["objects"]["x"]["word"]["origin_bookmark"] = "Chart"
    assert evaluate(config, root=tmp_path)["objects"]["x"]["word"]["origin_copy"]["contents_equal"] is False
    config["objects"]["x"]["word"]["origin_bookmark"] = "NotThere"
    copy = evaluate(config, root=tmp_path)["objects"]["x"]["word"]["origin_copy"]
    assert copy["status"] == "unverified" and copy["word"]["state"] == "unresolved_bookmark"
    del config["objects"]["x"]["origin"]
    with pytest.raises(ValueError, match="requires a bound Origin"):
        evaluate(config, root=tmp_path)
