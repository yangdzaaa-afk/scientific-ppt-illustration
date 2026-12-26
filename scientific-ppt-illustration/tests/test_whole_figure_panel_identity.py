# SPDX-License-Identifier: MIT
"""A request for a whole figure cannot promote an attached panel to the full artwork."""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile
import sys

import pytest
from docx import Document
from docx.oxml import OxmlElement
from lxml import etree as E
from pptx import Presentation

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from figure_sync import bindings
from linked_figure_identity import verify
from native_scripts import W
from scientific_ppt import plan_request, run_request
from test_word_figure_image_entry import Q, files


def manuscript(tmp_path, chunks, mode="simple", *, second=False):
    src, img, _ = files(tmp_path, complex=mode == "complex")
    d = Document(src)
    target = [p for p in d.paragraphs if p.style.name == "Caption"][-1]
    if mode == "literal":
        f = target._p.find(W + "fldSimple")
        f.addprevious(deepcopy(f[0])); target._p.remove(f)
    target.runs[-1].text = chunks[0]
    for chunk in chunks[1:]:
        target.add_run(chunk).italic = True
    # A distinct, independently bound B panel is permitted and can be present.
    if second:
        caption = [p for p in d.paragraphs if p.style.name == "Caption"][0]
        caption.text = "Fig. 2b. Separate control."
    p = d.add_paragraph()
    math = OxmlElement("m:oMath"); r = OxmlElement("m:r"); t = OxmlElement("m:t")
    t.text = "x+y"; r.append(t); math.append(r); p._p.append(math)
    ins = OxmlElement("w:ins"); ins.set(W + "id", "25"); ins.set(W + "author", "Coauthor")
    r = OxmlElement("w:r"); t = OxmlElement("w:t"); t.text = "retain"; r.append(t); ins.append(r); p._p.append(ins)
    d.save(src)
    return src, img


@pytest.mark.parametrize("chunks,mode,second", [
    (["(a). Individual sample."], "simple", True),
    ([" (A) Individual sample."], "literal", False),
    (["(", "a", ")", ". Individual sample."], "complex", False),
    ([" ", "(", "b). Other trace."], "simple", False),
    (["（c）. Control."], "complex", False),
    (["b. Sample."], "literal", False),
    ([".", "1. Section-local figure."], "simple", False),
])
def test_member_label_refuses_whole_figure_at_plan_and_apply(tmp_path, chunks, mode, second):
    src, img = manuscript(tmp_path, chunks, mode, second=second)
    out = tmp_path / "wrong.docx"; originals = [p.read_bytes() for p in (src, img)]
    plan = plan_request(Q, sources=[src, img])
    assert plan["source_binding"]["state"] == "invalid_supplied_input"
    assert run_request(Q, sources=[img, src], destination=out)["status"] == "needs_input"
    assert originals == [p.read_bytes() for p in (src, img)] and not out.exists()


@pytest.mark.parametrize("chunks,mode", [
    ([". (a) Sample and (b) control."], "simple"),
    ([":", " (a) Sample; (b) control."], "complex"),
    (["：", "（a）与（b）。"], "literal"),
    (["."], "complex"),
    ([""], "simple"),
])
def test_existing_complete_caption_and_all_other_objects_survive(tmp_path, chunks, mode):
    src, img = manuscript(tmp_path, chunks, mode)
    out = tmp_path / "candidate.docx"; originals = [p.read_bytes() for p in (src, img)]
    assert plan_request(Q, sources=[src, img])["source_binding"]["state"] == "bound_not_executed"
    assert not out.exists()
    state = run_request(Q, sources=[src, img], destination=out)
    assert state["status"] == "succeeded"
    rep = state["artifacts"]["result_1"]["metadata"]["report"]
    with ZipFile(src) as old, ZipFile(out) as new:
        doc = "word/document.xml"
        x, y = (E.fromstring(z.read(doc)) for z in (old, new))
        draw = "{http://schemas.openxmlformats.org/drawingml/2006/main}blip"
        embed = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}embed"
        rid = [n.get(embed) for n in x.iter(draw)]
        assert len(rid) == 2
        assert [n.get(embed) for n in y.iter(draw)][0] == rid[0]
        list(y.iter(draw))[1].set(embed, rid[1])
        assert E.tostring(x, method="c14n") == E.tostring(y, method="c14n")
        assert set(new.namelist()) - set(old.namelist()) == {rep["new_part"]}
        assert new.read(rep["new_part"]) == img.read_bytes()
        assert all(old.read(n) == new.read(n) for n in old.namelist()
                   if n not in (doc, "word/_rels/document.xml.rels", "docProps/core.xml", "[Content_Types].xml"))
    assert originals == [p.read_bytes() for p in (src, img)]


@pytest.mark.parametrize("suffix,whole", [("(a). Sample.", False), (". (a) Sample. (b) Blank.", True)])
def test_registered_picture_and_named_ppt_cannot_override_member_label(tmp_path, suffix, whole):
    src, img = manuscript(tmp_path, [suffix], second=False)
    doc = dict(source=str(src), sha256=sha256(src.read_bytes()).hexdigest(), image={"name": "Chosen"})
    deck = Presentation(); slide = deck.slides.add_slide(deck.slide_layouts[6]); slide.name = "Figure 2"
    slide.shapes.add_picture(str(img), 0, 0); dest = tmp_path / "source.pptx"; deck.save(dest)
    if whole:
        assert verify(tmp_path, {"main.docx": doc}, "2")["requested"] == "2"
        assert bindings(src, dest, ["Figure 2"])[0]["drawing"] == "Chosen"
    else:
        for action in (lambda: verify(tmp_path, {"main.docx": doc}, "2"),
                       lambda: bindings(src, dest, ["Figure 2"])):
            with pytest.raises(ValueError, match="whole-Figure"):
                action()
