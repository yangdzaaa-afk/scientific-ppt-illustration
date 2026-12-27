# SPDX-License-Identifier: MIT
"""Registered native chart descendants and explicit companions own real workbook bytes."""
import csv
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys
from zipfile import ZipFile

from docx import Document
from docx.shared import Mm as Wmm
from lxml import etree
from openpyxl import load_workbook
from PIL import Image
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.util import Mm
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"scripts"))
from native_panel_charts import C
from paper_series import register
from scientific_ppt import main

def save(p, obj):
    p.write_text(json.dumps(obj), encoding="utf8")
    return p

def h(p):
    return sha256(p.read_bytes()).hexdigest()

def samples(path):
    rows = list(csv.reader(path.read_text().splitlines()))
    data = CategoryChartData()
    data.categories = [r[0] for r in rows[1:]]
    for i, title in enumerate(rows[0][1:], 1):
        data.add_series(title, [int(r[i]) for r in rows[1:]])
    return data

def build(tmp):
    (tmp/"observed.csv").write_text("Stage,Duration,Idle\nA,11,4\nB,19,8\nC,13,6\n")
    (tmp/"corrected.csv").write_text("Stage,Duration,Idle\nA,11,4\nB,27,8\nC,13,6\n")
    deck = Presentation()
    deck.slide_width, deck.slide_height = Mm(180), Mm(90)
    deck.slides.add_slide(deck.slide_layouts[6]).shapes.add_textbox(0, 0, Mm(110), Mm(9)).text="Other slide"
    page = deck.slides.add_slide(deck.slide_layouts[6])
    def chart(container, name, x, y):
        shape=container.add_chart(XL_CHART_TYPE.LINE,Mm(x),Mm(y),Mm(47),Mm(31),samples(tmp/"observed.csv"))
        shape.name=name
        return shape
    group=page.shapes.add_group_shape();group.name="Overview"
    inner=group.shapes.add_group_shape();inner.name="Inset frame"
    nested=chart(inner.shapes,"Response",7,18)
    # A peer shape with the same name inside another group is not an identity.
    peer=page.shapes.add_group_shape();peer.name="Control"
    other=chart(peer.shapes,"Response",119,18)
    companion=chart(page.shapes,"Inset",61,18)
    unrelated=chart(page.shapes,"Unregistered",63,55)
    for i,name in enumerate(("Overview","Control")):
        t=page.shapes.add_textbox(Mm(5+114*i),Mm(4),Mm(50),Mm(11))
        t.text=f"({'ab'[i]}) {name}";t.name=f"{name} label"
    page.shapes.add_textbox(Mm(8),Mm(67),Mm(49),Mm(9)).text="Hand annotation"
    deck.save(tmp/"registered.pptx")
    Image.new("RGB",(180,90),"#edf2ed").save(tmp/"page.png")
    docs={}
    for role in ("main","si"):
        name=f"{role}.docx";d=Document()
        d.add_paragraph("Unrelated saved note")
        d.add_picture(str(tmp/"page.png"),width=Wmm(33))._inline.docPr.name="independent"
        d.add_paragraph("Separation")
        d.add_picture(str(tmp/"page.png"),width=Wmm(90))._inline.docPr.name="comparison"
        d.add_paragraph("Figure 4. Run profiles." if role=="main" else "Figure S7. Companion profiles.",style="Caption")
        d.save(tmp/name);docs[name]={"source":name,"role":role,"image":{"name":"comparison","isolate":True}}
    recipe={"base":"registered.pptx","slide":2,"panels":{
        "active":{"name":"Overview","label":"Overview label","also":["Inset"]},
        "control":{"name":"Control","label":"Control label"}},"documents":docs}
    register(save(tmp/"recipe.json",recipe),tmp/"series.json")
    bind={"sources":{"observations":"observed.csv"},"objects":{"run":{"inputs":["observations"]}},
          "documents":{k:{"source":k} for k in docs}}
    save(tmp/"bind.json",bind)
    save(tmp/"audit.json",{"series":"series.json","bindings":"bind.json","word":{"before":"main.docx","after":"main.docx"},
                          "ppt":{"before":"original.pptx","after":"registered.pptx"}})
    save(tmp/"changes.json",{})
    (tmp/"original.pptx").write_bytes((tmp/"registered.pptx").read_bytes())
    return {"slide_id":page.slide_id,"primary":group.shape_id,"inner":inner.shape_id,"nested":nested.shape_id,
            "companion":companion.shape_id,"unregistered":unrelated.shape_id,"peer":peer.shape_id,"other":other.shape_id}

def shapes(container):
    for s in container:
        yield s
        if hasattr(s,"shapes"):yield from shapes(s.shapes)

def revise_input(tmp, id_, mode="both"):
    # Simulated approved experiment correction: rewrite only the actual OPC owner parts.
    src=tmp/"registered.pptx";deck=Presentation(src)
    target=next(s for s in shapes(deck.slides[1].shapes) if s.shape_id==id_)
    c=target.chart
    chart_part=str(c.part.partname).lstrip("/")
    book_part=str(c.part.chart_workbook.xlsx_part.partname).lstrip("/")
    c.replace_data(samples(tmp/"corrected.csv"))
    parts={}
    if mode in ("both","cache"):parts[chart_part]=c.part.blob
    if mode in ("both","book"):parts[book_part]=c.part.chart_workbook.xlsx_part.blob
    with ZipFile(src) as z:
        members={n:parts.get(n,z.read(n)) for n in z.namelist()}
    with ZipFile(src,"w") as z:
        for n,b in members.items():z.writestr(n,b)
    return chart_part,book_part

def native_values(path, id_):
    deck=Presentation(path);c=next(s for s in shapes(deck.slides[1].shapes) if s.shape_id==id_).chart
    with BytesIO(c.part.chart_workbook.xlsx_part.blob) as f:
        wb=load_workbook(f,read_only=True,data_only=False)
        try: values=list(wb.active.values)
        finally:wb.close()
    return [(s.name,tuple(s.values)) for s in c.series], values

def invoke(tmp, cmd, capsys, out=None):
    if cmd=="audit":
        args=["--request","合并系列绑定、Word 版本和 PPT 版本的论文级审计","--source",str(tmp/"audit.json")]
    else:
        args=["--request","把正文、SI 和 PPT 的图稿修改同步起来","--source",str(tmp/"series.json"),
              "--source",str(tmp/"changes.json"),"--allow-host","--output",str(out)]
    try:main([*args,"--brief","--execute"])
    except SystemExit as exc:assert exc.code==2
    return json.loads(capsys.readouterr().out)

@pytest.mark.parametrize("member,key,mode,components",[
    ("nested","active","book",["workbook"]),
    ("nested","active","both",["definition","series_data","workbook"]),
    ("companion","active","cache",["definition","series_data"]),
    ("other","control","both",["definition","series_data","workbook"]),
])
def test_registered_member_chart_changes_attach_to_logical_panel_and_stop_sync(tmp_path,capsys,monkeypatch,
                                                                              member,key,mode,components):
    ids=build(tmp_path);chart_id=ids[member];revise_input(tmp_path,chart_id,mode)
    before={p:h(p) for p in tmp_path.iterdir() if p.is_file()}
    audit=invoke(tmp_path,"audit",capsys)["result"]["metadata"]["report"]
    found=[x for x in audit["checks"]["series"]["detected"] if x["field"]=="native_chart_source_changed"]
    assert len(found)==1, audit["checks"]["series"]
    row=found[0]
    assert (row["panel"],row["slide_id"],row["shape_id"],row["components"])==(key,ids["slide_id"],chart_id,components)
    path=[ids["primary"],ids["inner"]] if member=="nested" else [ids["peer"]] if member=="other" else []
    assert row["before_group_ids"]==row["current_group_ids"]==path
    assert row["panel_shape_id"]==ids["peer" if key=="control" else "primary"]
    assert {x["document"] for x in row["registered_word_images_for_review"]}=={"main.docx","si.docx"}
    calls=[]
    monkeypatch.setattr("figure_panels.preview",lambda *args,**kw:calls.append(1))
    out=tmp_path/"candidate";r=invoke(tmp_path,"sync",capsys,out)
    assert r["status"]=="failed" and "native_chart_source_changed" in str(r["errors"])
    assert not calls and not out.exists()
    assert all(h(p)==v for p,v in before.items())
    caches,rows=native_values(tmp_path/"registered.pptx",chart_id)
    assert caches==[("Duration",(11, 19 if mode=="book" else 27,13)),("Idle",(4,8,6))]
    assert rows[2]==("B",19 if mode=="cache" else 27,8)

def test_unregistered_chart_update_not_assigned_to_neighbor_panel(tmp_path,capsys):
    ids=build(tmp_path);revise_input(tmp_path,ids["unregistered"])
    result=invoke(tmp_path,"audit",capsys)["result"]["metadata"]["report"]
    assert not any(x["field"].startswith("native_chart_") for x in result["checks"]["series"]["detected"])
    assert native_values(tmp_path/"registered.pptx",ids["nested"])==native_values(tmp_path/"original.pptx",ids["nested"])



def alter_member(tmp, ids, action):
    deck=tmp/"registered.pptx"
    with ZipFile(deck) as z:parts={p:z.read(p) for p in z.namelist()}
    part="ppt/slides/slide2.xml";root=etree.fromstring(parts[part])
    def node(id_):
        return next(n for n in root.iter("{*}cNvPr") if n.get("id")==str(id_)).getparent().getparent()
    shape=node(ids["nested"])
    if action=="reparent":node(ids["primary"]).append(shape)
    elif action=="remove":shape.getparent().remove(shape)
    elif action=="rename":next(shape.iter("{*}cNvPr")).set("name","Updated caption text")
    elif action=="duplicate":next(node(ids["unregistered"]).iter("{*}cNvPr")).set("id",str(ids["nested"]))
    elif action=="external":
        chart=next(s for s in shapes(Presentation(deck).slides[1].shapes) if s.shape_id==ids["nested"]).chart
        relpart="ppt/charts/_rels/"+str(chart.part.partname).split("/")[-1]+".rels"
        rels=etree.fromstring(parts[relpart]);rel=next(iter(rels))
        rel.set("TargetMode","External");rel.set("Target","https://example.invalid/not-followed.xlsx")
        parts[relpart]=etree.tostring(rels)
    elif action=="rewrap":
        chart=next(s for s in shapes(Presentation(deck).slides[1].shapes) if s.shape_id==ids["nested"]).chart
        bookpart=str(chart.part.chart_workbook.xlsx_part.partname).lstrip("/")
        buf=BytesIO()
        with ZipFile(BytesIO(parts[bookpart])) as current, ZipFile(buf,"w") as updated:
            for n in reversed(current.namelist()):updated.writestr(n,current.read(n))
        parts[bookpart]=buf.getvalue()
    else:raise AssertionError(action)
    if action not in ("external","rewrap"):parts[part]=etree.tostring(root)
    with ZipFile(deck,"w") as z:
        for n,b in parts.items():z.writestr(n,b)


@pytest.mark.parametrize("action,expected,components",[
    ("reparent","native_chart_source_changed",["group_binding"]),("remove","native_chart_source_changed",["binding"]),
    ("external","native_chart_source_unverified",["source_state"]),("rename",None,[]),("rewrap",None,[]),
])
def test_ownership_path_and_supported_dependency_state(tmp_path,action,expected,components):
    from paper_series import audit
    ids=build(tmp_path);alter_member(tmp_path,ids,action)
    result=audit(tmp_path/"series.json",tmp_path/"bind.json")
    rows=[r for r in result["detected"] if r["field"].startswith("native_chart_")]
    if expected:
        assert len(rows)==1
        row=rows[0]
        assert (row["field"],row["shape_id"],row["components"])==(expected,ids["nested"],components)
        if action=="external":
            assert row["current"]["state"]=="unverified" and "example.invalid" not in repr(row)
    else:assert not rows


def test_duplicate_id_in_unrelated_shape_disallows_cross_binding(tmp_path):
    from paper_series import audit
    ids=build(tmp_path);alter_member(tmp_path,ids,"duplicate")
    with pytest.raises(ValueError,match="ambiguous native chart or ancestor"):
        audit(tmp_path/"series.json",tmp_path/"bind.json")


@pytest.mark.parametrize("action",["remove","rename","external"])
def test_older_registration_never_invents_unsaved_member_source_baseline(tmp_path,action):
    from paper_series import audit
    ids=build(tmp_path);path=tmp_path/"series.json";old=json.loads(path.read_bytes())
    old["panels"]["active"].pop("member_chart_sources")
    save(path,old);orig=h(path)
    assert not any(x["field"].startswith("native_chart_") for x in audit(path,tmp_path/"bind.json")["detected"])
    alter_member(tmp_path,ids,action)
    found=[x for x in audit(path,tmp_path/"bind.json")["detected"] if x["field"].startswith("native_chart_")]
    assert found and all(x["before"] is None and x["components"]==[] for x in found)
    assert {x["field"] for x in found} <= {"native_chart_baseline_unavailable","native_chart_source_unverified"}
    assert h(path)==orig


def test_pure_registered_group_reports_last_chart_removed_even_without_companion(tmp_path):
    from paper_series import audit
    ids=build(tmp_path);cfg=json.loads((tmp_path/"recipe.json").read_bytes())
    cfg["panels"]["active"].pop("also")
    reg=tmp_path/"legacy.json";m=register(save(tmp_path/"single.json",cfg),reg)
    m["panels"]["active"].pop("member_chart_sources");save(reg,m)
    alter_member(tmp_path,ids,"remove")
    row=next(x for x in audit(reg,tmp_path/"bind.json")["detected"] if x["field"]=="native_chart_baseline_unavailable")
    assert row["shape_id"]==ids["primary"] and row["before"] is None and row["current"] is None


def test_shared_chart_part_reports_each_registered_owner_not_one_hash_match(tmp_path):
    from paper_series import audit
    ids=build(tmp_path);path=tmp_path/"registered.pptx";saved=Presentation(path)
    page=saved.slides[1];nested=next(s for s in shapes(page.shapes) if s.shape_id==ids["nested"])
    other=next(s for s in shapes(page.shapes) if s.shape_id==ids["other"])
    original=nested._element.xpath("a:graphic/a:graphicData/c:chart")[0]
    peer=other._element.xpath("a:graphic/a:graphicData/c:chart")[0]
    rid="{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
    peer.set(rid,original.get(rid))
    saved.save(path)
    reg=tmp_path/"shared.json";register(tmp_path/"recipe.json",reg)
    revise_input(tmp_path,ids["nested"])
    diffs=[r for r in audit(reg,tmp_path/"bind.json")["detected"] if r["field"]=="native_chart_source_changed"]
    assert {(r["panel"],r["shape_id"]) for r in diffs}=={("active",ids["nested"]),("control",ids["other"])}
    assert len({r["current"]["chart_part"] for r in diffs})==1


def test_unverified_legacy_external_chart_is_reviewed_even_without_package_delta(tmp_path):
    from paper_series import audit
    ids=build(tmp_path);alter_member(tmp_path,ids,"external")
    reg=tmp_path/"current.json";m=register(tmp_path/"recipe.json",reg)
    m["panels"]["active"].pop("member_chart_sources");save(reg,m)
    rows=audit(reg,tmp_path/"bind.json")["detected"]
    assert any(r["field"]=="native_chart_source_unverified" and r["shape_id"]==ids["nested"] for r in rows)
    assert not any(r["field"]=="manual_edits" for r in rows)


def test_malformed_saved_member_evidence_is_not_accepted_as_empty(tmp_path):
    from paper_series import audit
    build(tmp_path);reg=tmp_path/"series.json";m=json.loads(reg.read_bytes())
    m["panels"]["active"]["member_chart_sources"]=[];save(reg,m)
    with pytest.raises(ValueError,match="invalid registered chart member evidence"):
        audit(reg,tmp_path/"bind.json")
