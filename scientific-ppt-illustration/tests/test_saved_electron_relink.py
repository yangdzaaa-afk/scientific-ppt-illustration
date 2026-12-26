# SPDX-License-Identifier: MIT
"""Real editable OLE structures and original atom-bound native annotations, not bitmaps."""
from hashlib import sha256
import json
from pathlib import Path
import sys
from zipfile import ZipFile
from lxml import etree as E
import pytest
from pptx import Presentation
from pptx.util import Pt
from pptx.oxml.ns import qn

K = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(K / "scripts"))
from check_chemdraw import inspect_presentation
from edit_native import _identity, _metadata
from organic_links import KEY, _geometry_key
from organic_overlay_request import apply, intent, preflight
from organic_synthesis import build
from scientific_ppt import plan_request, run_request

Q = "第2页分子已平移，请把电子箭头重新对齐到原来的原子和键，保留分子结构和其他页面"
def digest(p): return sha256(p.read_bytes()).hexdigest()

@pytest.mark.parametrize("q", [
    Q, "第2页分子已平移，重新对齐原有的电子箭头到原来的原子和键，分子结构保持不变",
    "第2页分子已平移，重连电子箭头，其他页保持不变",
    "第2页分子已平移，重连电子箭头，分子结构和其他页面均保持不变",
    "移动分子后，重新连接第2页已有的电子流箭头和孤对电子，不改结构",
    "Relink the existing electron arrows on slide 2 after translating the molecule frames.",
    "Realign the existing electron arrows on slide 2 to their original atom and bond anchors.",
])
def test_intent(q):
    assert intent(q) == {"slide": 2}
    assert plan_request(q)["route"]["route"] == "organic_mechanism"

@pytest.mark.parametrize("q", [
    Q.replace("第2页","第1、2页"), Q.replace("第2页","第1页和第2页"), Q.replace("第2页",""),
    Q + "，其他页保持不变，替换分子", Q + "，新分子结构保持不变",
    Q + "，把分子改成乙醇，其他页面保持不变", Q + "，配体氧化态保持不变",
    Q + "，改成单电子", Q + "，再修改颜色", "不要重新对齐第2页电子箭头",
    "请移动分子和重新对齐第2页电子箭头", "Relink the electron arrows on slide 2 to a new atom.",
    "只读检查第2页电子箭头，不要重新对齐",
])
def test_scope(q):
    assert intent(q).get("issue")
    assert intent("按作者机理画电子箭头") is None

@pytest.fixture(scope="module")
def source(tmp_path_factory):
    directory = tmp_path_factory.mktemp("existing")
    spec = json.loads((K/"examples/organic-events.json").read_text())
    spec["pages"] = spec["pages"][:2]
    original, moved = directory/"original.pptx", directory/"moved.pptx"
    build(spec, original)
    deck=Presentation(original)
    phenol=next(s for s in deck.slides[1].shapes if s.name=="Step 2 / phenol")
    phenol.left+=Pt(4.8);phenol.top-=Pt(2.4)
    deck.save(moved)
    return original,moved

def change_part(src,out,name,transform):
    with ZipFile(src) as z, ZipFile(out,"w") as w:
        for row in z.infolist():
            blob=z.read(row)
            w.writestr(row, transform(blob) if row.filename==name else blob)
    return out

def test_translation_real_geometry_only(source,tmp_path):
    original,moved=source;out=tmp_path/"safe.pptx"
    h=digest(moved); plan=plan_request(Q,sources=[moved])
    b=plan["source_binding"]
    assert b["state"]=="bound_not_executed" and b["parameters"]=={"slide":2,"source_sha256":h,"linked":2,"updated":1,"shapes":4}
    result=run_request(Q,sources=[moved],destination=out)
    assert result["status"]=="succeeded" and result["artifacts"]["result_1"]["metadata"]["report"]==b["parameters"]
    with ZipFile(moved) as before, ZipFile(out) as after:
        assert before.namelist()==after.namelist()
        assert [k for k in before.namelist() if before.read(k)!=after.read(k)]==["ppt/slides/slide2.xml"]
    assert inspect_presentation(out,edited=True)==inspect_presentation(original,edited=True)
    assert h==digest(moved)
    a,c=(list(Presentation(p).slides[1].shapes) for p in (moved,out))
    assert [(s.shape_id,s.name) for s in a]==[(s.shape_id,s.name) for s in c]
    changed=[s.name for s,t in zip(a,c) if s._element.tag==qn("p:sp") and _geometry_key(s)!=_geometry_key(t)]
    assert len(changed)==4 and any(n.startswith("Proton transfer ") for n in changed)
    assert next(s for s in c if s.name.startswith("Proton transfer "))._element.xpath('.//a:prstDash[@val="dash"]')
    assert run_request(Q,sources=[out],destination=tmp_path/"unnecessary.pptx")["status"]=="needs_input"
    assert not (tmp_path/"unnecessary.pptx").exists()

def test_bound_paint_preserved(source,tmp_path):
    path=tmp_path/"styled.pptx"
    deck=Presentation(source[1]);arrow=next(s for s in deck.slides[1].shapes if s.name=="Electron flow 2.1")
    stroke=arrow._element.xpath(".//a:ln/a:solidFill/a:srgbClr")[0];stroke.set("val","1837A5");deck.save(path)
    out=tmp_path/"out.pptx";r=run_request(Q,sources=[path],destination=out);assert r["status"]=="succeeded"
    arrow=next(s for s in Presentation(out).slides[1].shapes if s.name=="Electron flow 2.1")
    assert arrow._element.xpath(".//a:ln/a:solidFill/a:srgbClr")[0].get("val")=="1837A5"

@pytest.mark.parametrize("kind",["same","absent","missing-page","extra","unlinked","resized","cropped","preview-rotated","rotated","flip","manual","duplicate-id","missing-mark","changed-cdx","signature","macro","protected","invalid-zip","invalid-json"])
def test_real_failures_no_output(source,tmp_path,kind):
    orig,moved=source;input_file=tmp_path/"f.pptx";out=tmp_path/"never.pptx";sources=[moved];q=Q
    if kind=="same":sources=[orig]
    elif kind=="absent":sources=[]
    elif kind=="extra":sources=[orig,moved]
    elif kind=="missing-page":q=Q.replace("第2页","第20页")
    elif kind=="unlinked":
        d=Presentation();d.slides.add_slide(d.slide_layouts[6]);d.save(input_file);sources=[input_file];q=Q.replace("第2页","第1页")
    elif kind in {"invalid-zip","invalid-json"}:
        input_file.write_bytes(b"not a PPTX" if kind=="invalid-zip" else b"{}");sources=[input_file]
    elif kind in {"macro","signature","protected"}:
        if kind=="protected":
            def edit(blob):
                root=E.fromstring(blob);E.SubElement(root,qn("p:modifyVerifier"));return E.tostring(root)
            change_part(moved,input_file,"ppt/presentation.xml",edit)
        else:
            def edit(blob):
                root=E.fromstring(blob);E.SubElement(root,root.tag.replace("Types","Override"),PartName="/ppt/vbaProject.bin" if kind=="macro" else "/_xmlsignatures/sig1.xml",ContentType="application/vnd.ms-office.vbaProject" if kind=="macro" else "application/vnd.openxmlformats-package.digital-signature-xmlsignature+xml");return E.tostring(root)
            change_part(moved,input_file,"[Content_Types].xml",edit)
        sources=[input_file]
    else:
        deck=Presentation(moved);p=deck.slides[1];frame=next(s for s in p.shapes if s.name=="Step 2 / phenol")
        arrow=next(s for s in p.shapes if s.name=="Electron flow 2.1")
        if kind=="resized":frame.width+=Pt(2)
        if kind=="cropped":
            E.SubElement(frame._element.xpath(".//p:pic/p:blipFill")[0],qn("a:srcRect"),t="15000")
        if kind=="preview-rotated":frame._element.xpath(".//p:pic/p:spPr/a:xfrm")[0].set("rot","600000")
        if kind=="rotated":frame.rotation=2
        if kind=="flip":frame._element.find(qn("p:xfrm")).set("flipH","1")
        if kind=="manual":arrow.left+=Pt(3)
        if kind=="duplicate-id":_identity(arrow._element).set("id",str(frame.shape_id))
        if kind=="missing-mark":arrow._element.getparent().remove(arrow._element)
        if kind=="changed-cdx":
            rid=frame._element.xpath(".//a:blip")[0].get(qn("r:embed"));part=frame.part.related_part(rid);part._blob+=b"changed-preview"
        deck.save(input_file);sources=[input_file]
    pins=[digest(f) for f in sources];r=run_request(q,sources=sources,destination=out)
    assert r["status"]=="needs_input" and not out.exists(),(kind,r["nodes"])
    assert [digest(f) for f in sources]==pins

def test_stale_input_and_existing_output(source,tmp_path):
    orig,moved=source;h=digest(moved);edit=intent(Q);bind=preflight(moved,h,edit)
    with pytest.raises(ValueError,match="changed"):
        apply(orig,tmp_path/"stale.pptx",h,edit,bind)
    already=tmp_path/"already.pptx";already.write_bytes(b"existing")
    with pytest.raises(ValueError,match="new PPTX"):
        apply(moved,already,h,edit,bind)
    assert already.read_bytes()==b"existing" and not (tmp_path/"stale.pptx").exists()
