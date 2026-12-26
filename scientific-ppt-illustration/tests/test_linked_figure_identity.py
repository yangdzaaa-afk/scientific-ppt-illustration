# SPDX-License-Identifier: MIT
"""Selection attestation comes from the bound main caption; not the source filename, slide or SI."""
from copy import deepcopy
from pathlib import Path
import json
import sys

import pytest
from docx import Document
from docx.oxml import OxmlElement
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from linked_figure_identity import verify
from manuscript_objects import apply
from native_scripts import W
from origin_package import digest
from paper_series import register
from route_support import linked_figure_number
from scientific_ppt import run_request
from test_paper_series import calls, linked_sources, save


def source(tmp):
    raw = tmp / "raw.docx"
    d = Document()
    d.add_paragraph("@prior", style="Caption")
    d.add_paragraph("@bound", style="Caption")
    d.add_paragraph("See @r.")
    d.save(raw)
    result = tmp / "arbitrary.docx"
    apply(raw, {"objects": [
        {"id": "Alpha", "kind": "Figure", "anchor": "@prior", "caption": "Neighbor."},
        {"id": "Beta", "kind": "Figure", "anchor": "@bound", "caption": "(a) Test. (b) Control."}],
        "references": [{"anchor": "@r", "target": "Beta"}]}, result)
    return result


def row(p, *, role="main", links=("Beta",), **extra):
    data = dict(source=str(p), sha256=digest(p.read_bytes()), role=role, **extra)
    if links:
        data["links"] = [dict(bookmark=k, reorder=True, mentions={"K": "({mark}) Test."}) for k in links]
    return data


def test_only_registered_caption_counts_even_when_requested_number_exists_elsewhere(tmp_path):
    p = source(tmp_path)
    docs = {"main.docx": row(p), "supp.docx": row(p, role="si", links=("Alpha",))}
    assert verify(tmp_path, docs, "2") == {"requested": "2", "main_document_captions": {"main.docx": "2"}}
    with pytest.raises(ValueError, match=r"requested Figure 1.*Figure 2"):
        verify(tmp_path, docs, "1")


@pytest.mark.parametrize("kind", ["unknown","two-bound","two-main","si-only","duplicate-caption","dangling",
                                  "stale","dirty","hidden","wrong-kind","broken-reset","duplicate-bookmark",
                                  "plain-digits","prose-mention","range","decimal","missing-end","edited-input"])
def test_unverified_identity_needs_review(tmp_path, kind):
    p = source(tmp_path)
    d = Document(p); para = d.paragraphs[1]._p
    seq = para.find(W+"fldSimple")
    links = ("Beta",)
    if kind == "unknown":
        links = ()
    elif kind == "two-bound":
        links = ("Alpha","Beta")
    elif kind == "dangling":
        links = ("Fig9",)
    elif kind == "duplicate-caption":
        d.add_paragraph("Figure 2. A competing figure.", style="Caption")
    elif kind == "stale":
        d.paragraphs[2]._p.find(W+"fldSimple").find(W+"r/"+W+"t").text = "Figure 99"
    elif kind == "dirty":
        seq.set(W+"dirty","true")
    elif kind == "hidden":
        seq.find(W+"r").get_or_add_rPr().append(OxmlElement("w:vanish"))
    elif kind == "wrong-kind":
        seq.set(W+"instr", r" SEQ Table \* ARABIC ")
    elif kind == "broken-reset":
        seq.set(W+"instr", r" SEQ Figure \r 9 \* ARABIC ")
    elif kind == "duplicate-bookmark":
        para.append(deepcopy(para.find(W+"bookmarkStart")))
    elif kind == "missing-end":
        para.remove(para.find(W+"bookmarkEnd"))
    elif kind in {"plain-digits","prose-mention","range","decimal"}:
        # Keep the real bookmark; no drawing name or unrelated figure may rescue this.
        para.remove(seq)
        d.paragraphs[2]._p.getparent().remove(d.paragraphs[2]._p)  # no stale REF to mask this control
        text = {"plain-digits":"2","prose-mention":"See Figure 2","range":"Figure 2–4","decimal":"Figure 2.3"}[kind]
        para.find(W+"r/"+W+"t").text = text
    d.save(p)
    docs = {"Main.docx":row(p,links=links)}
    if kind == "two-main":
        docs["another.docx"] = row(p,links=("Alpha",))
    if kind == "si-only":
        docs["Main.docx"]["role"]="si"
    if kind == "edited-input":
        docs["Main.docx"]["sha256"]="0"*64
    with pytest.raises(ValueError,match="Review required"):
        verify(tmp_path,docs,"2")


@pytest.mark.parametrize("prefix,number",[("Figure 12. ", "12"),("Fig. 7: ", "7"),("图 19：", "19")])
def test_registered_plain_caption_is_supported_without_expecting_seq_or_guessing_si(tmp_path, prefix, number):
    d=Document();p=d.add_paragraph(style="Caption")
    start=OxmlElement("w:bookmarkStart");start.set(W+"id","1");start.set(W+"name","bound");p._p.append(start)
    p.add_run(prefix);p.add_run("(a) Synthetic. (b) Control.")
    end=OxmlElement("w:bookmarkEnd");end.set(W+"id","1");p._p.append(end)
    output=tmp_path/"Figure99.docx";d.save(output)
    assert verify(tmp_path,{"doc.docx":row(output,links=("bound",))},number)["requested"]==number


def test_a_body_mention_scoped_by_bookmark_is_not_a_plain_caption(tmp_path):
    p=source(tmp_path); d=Document(p); cap=d.paragraphs[1]
    cap.style="Normal"
    cap._p.find(W+"r/"+W+"t").text="Figure 2. "
    cap._p.remove(cap._p.find(W+"fldSimple"));d.save(p)
    info=row(p);info["links"][0]["reorder"]=False
    with pytest.raises(ValueError,match="unique"):
        verify(tmp_path,{"doc.docx":info},"2")


def test_explicit_seq_reset_agrees_with_ordinary_ref_cache(tmp_path):
    p=source(tmp_path);d=Document(p);f=d.paragraphs[1]._p.find(W+"fldSimple")
    f.set(W+"instr",r" SEQ Figure \r 7 \* ARABIC ");f.find(W+"r/"+W+"t").text="7"
    d.paragraphs[2]._p.find(W+"fldSimple").find(W+"r/"+W+"t").text="Figure 7";d.save(p)
    assert verify(tmp_path,{"doc.docx":row(p)},"7")["requested"]=="7"


def test_only_adjacent_caption_of_selected_image_is_eligible(tmp_path):
    p=tmp_path/"arbitrary.docx";pic=tmp_path/"p.png";Image.new("RGB",(12,12),"blue").save(pic)
    d=Document();d.add_paragraph("Figure 9. Unrelated.", style="Caption");d.add_paragraph("Results.")
    d.add_picture(str(pic))._inline.docPr.set("name","Figure 9")
    d.add_paragraph("Figure 2. Real caption.",style="Caption");d.save(p)
    image={"name":"Figure 9"};docs=lambda: {"Main.docx":row(p,links=(),image=image)}
    assert verify(tmp_path,docs(),"2")["requested"]=="2"
    with pytest.raises(ValueError,match="requested Figure 9"):
        verify(tmp_path,docs(),"9")
    d.paragraphs[1].style="Caption";d.paragraphs[1].text="Figure 7. Other neighbor.";d.save(p)
    with pytest.raises(ValueError,match="unique"):
        verify(tmp_path,docs(),"2")


def test_picture_agrees_with_registered_caption_if_it_points_somewhere_else(tmp_path):
    p=source(tmp_path);d=Document(p);pic=tmp_path/"p.png";Image.new("RGB",(12,12),"blue").save(pic)
    d.add_paragraph("Another result.")
    d.add_picture(str(pic))._inline.docPr.set("name","Selected")
    d.add_paragraph("Figure 3. Not the registered caption.",style="Caption");d.save(p)
    with pytest.raises(ValueError,match="disagree"):
        verify(tmp_path,{"Doc.docx":row(p,image={"name":"Selected"})},"2")


@pytest.mark.parametrize("text",["修改 Figure 3 和 Figure 9 后同步正文","替换图 3、9 后同步正文",
                                  "修改图 3–5 后同步正文","修改图 3.2 后同步正文","修改 Figure S3 后同步正文"])
def test_scoped_number_is_not_guessed_for_multiple_or_supplementary_only_targets(text):
    with pytest.raises(ValueError,match="Review required"):
        linked_figure_number(text)


def test_number_selection_never_votes_on_a_downstream_si_reference():
    assert linked_figure_number("调整 Figure 7b，然后同步正文和 SI 中的 Figure S3 的图注")=="7"
    assert linked_figure_number("改图 7 后同步正文")=="7"
    assert linked_figure_number("把图 7b 的图框向左移动，再同步正文和 SI")=="7"
    assert linked_figure_number("参照 Figure 3 的配色，修改图 7 后同步正文")=="7"
    assert linked_figure_number("同步正文和 SI 的图片") is None
    assert linked_figure_number("以 Figure 3 为示例，修改已有图稿后同步正文") is None


@pytest.mark.parametrize("req,expected",[
    ("修改 Figure 3 后同步正文和 SI 的图注和面板引用","failed"),
    ("修改 Figure 3 后同步正文和 SI","failed"),
    ("修改 Figure 1 后同步正文和 SI 的图注和面板引用","succeeded"),
    ("把正文、SI 和 PPT 的图稿修改同步起来","succeeded")])
def test_wrong_target_fails_before_native_render_and_correct_same_figure_still_links(tmp_path,calls,req,expected):
    _,changes=linked_sources(tmp_path);cfg=json.loads((tmp_path/"linked-config.json").read_text())
    del cfg["documents"]["talk.pptx"]
    manifest=tmp_path/"frozen.json";register(save(tmp_path/"registration.json",cfg),manifest)
    pins={p:digest(p.read_bytes()) for p in tmp_path.iterdir() if p.is_file()}
    out=tmp_path/"candidate";res=run_request(req,sources=[manifest,changes],destination=out,allow_host=True)
    assert res["status"]==expected, res["nodes"]
    if expected=="failed":
        assert not calls and not out.exists()
        assert "requested Figure 3" in res["nodes"][2]["error"]
    else:
        assert len(calls)==1 and (out/"figure.pptx").is_file()
        assert "(a) Warm O" in "".join(Document(out/"article.docx").paragraphs[0]._p.itertext())
        assert Document(out/"SI.docx").paragraphs[1].text=="See (b) Cold conditions and (a) Warm conditions."
        report=json.loads((out/"changes.json").read_text())
        assert ("figure_identity" in report)==("Figure 1" in req)
        assert not report["review"]
    assert all(digest(p.read_bytes())==h for p,h in pins.items())
