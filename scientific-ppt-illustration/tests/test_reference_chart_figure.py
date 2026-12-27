# SPDX-License-Identifier: MIT
"""Flat reference figures retain finite raw data, native chart workbooks and edit scope."""
from pathlib import Path
import csv, hashlib, json, sys
from zipfile import ZipFile

import numpy as np
from PIL import Image
from pptx import Presentation
from pptx.chart.data import XyChartData
import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from reference_chart_figure import _read_table, verify_chart_tables
from reference_reconstruction import build, plan
from scientific_ppt import run_request
from edit_native import patch_pptx, read_inventory


def fixture(tmp_path):
    ref=tmp_path/"reference.png"
    im=Image.new("RGB",(600,330),"white");im.paste("#2A7095",(20,50,250,120));im.save(ref)
    panels=[]
    for idx,kind in enumerate(("line","column")):
        raw="Time,Blue,Amber\r\n0,0,1\r\n2,3,4\r\n1,4,3\r\n"
        panels.append({"id":f"p{idx}","mark":"ab"[idx],"kind":kind,
                       "box":[.01+.50*idx,.14,.48,.83],"axes":["Time (s)","Rate (µmol h⁻¹)"],
                       "colors":["#2A7095","#B36229"],"table":{"csv":raw,
                       "sha256":hashlib.sha256(raw.encode()).hexdigest(),"provenance":"synthetic"}})
    spec={"source":ref.name,"sha256":hashlib.sha256(ref.read_bytes()).hexdigest(),"delivery_mode":"Native",
          "visual_review":False,"chart_figure":{"panels":panels,"shared_legend":[.28,.01,.44,.1]}}
    config=tmp_path/"reviewed.json";config.write_text(json.dumps(spec))
    return ref,config,spec


def test_source_bound_multi_panel_chart_to_actual_workbook_edit(tmp_path):
    ref,cfg,spec=fixture(tmp_path);original=(ref.read_bytes(),cfg.read_bytes())
    out=tmp_path/"drawing";state=run_request("按参考图重建可编辑PPT",sources=[ref,cfg],destination=out)
    assert state["status"]=="succeeded"
    report=json.loads((out/"reconstruction.json").read_text())
    assert report["backend"]=="native_chart_figure" and not report["reference_image_used"]
    assert all(r["cache_and_workbook_rows_match"] for r in report["native_workbook_readback"].values())
    assert (ref.read_bytes(),cfg.read_bytes())==original
    deck=out/"figure.pptx"; prs=Presentation(deck)
    charts=[s for s in prs.slides[0].shapes if s.has_chart]
    assert len(prs.slides)==1 and len(charts)==2 and [s.name for s in charts]==["p0","p1"]
    with ZipFile(deck) as z:
        assert not [k for k in z.namelist() if k.startswith("ppt/media/")]
        assert len([k for k in z.namelist() if k.startswith("ppt/embeddings/")])==2
    entries=[(p,*_read_table(p["table"])) for p in spec["chart_figure"]["panels"]]
    rows=entries[0][2]; rows[1][1]=7.5
    ds=XyChartData()
    for i,name in enumerate(entries[0][1][1:],1):
        series=ds.add_series(name)
        for row in rows:series.add_data_point(row[0],row[i])
    charts[0].chart.replace_data(ds)
    edited=tmp_path/"after.pptx";prs.save(edited)
    verify_chart_tables(edited,entries)
    with ZipFile(deck) as a, ZipFile(edited) as b:
        changed=[k for k in a.namelist() if a.read(k)!=b.read(k)]
        assert set(changed)-{"docProps/core.xml"} == {"ppt/charts/chart1.xml","ppt/embeddings/Microsoft_Excel_Sheet1.xlsx"}
    moved=tmp_path/"moved.pptx"
    patch_pptx(deck,moved,[{"slide":1,"semantic_id":"p0","move_mm":[1.0,0]}])
    def pos(f):return next(s for s in read_inventory(f)["slides"][0]["shapes"] if s.get("semantic_id")=="p0")["bounds_emu"]
    assert pos(moved)[0]-pos(deck)[0]==36_000 and pos(moved)[1:]==pos(deck)[1:]


@pytest.mark.parametrize("defect",["image_only","hash","source","overlap","nonfinite","duplicate","ragged","mixed_legend","embed","bad_kind"])
def test_do_not_silently_flatten_or_guess_scientific_data(tmp_path,defect):
    ref,cfg,s=fixture(tmp_path);p=s["chart_figure"]["panels"][0]
    if defect=="image_only": del p["table"]["csv"]
    if defect=="hash":p["table"]["sha256"]="0"*64
    if defect=="source":s["sha256"]="0"*64
    if defect=="overlap":s["chart_figure"]["panels"][1]["box"]=p["box"]
    if defect=="nonfinite" or defect=="ragged":
        raw=p["table"]["csv"].replace("0,0,1","0,nan,1" if defect=="nonfinite" else "0,1")
        p["table"].update(csv=raw,sha256=hashlib.sha256(raw.encode()).hexdigest())
    if defect=="duplicate":s["chart_figure"]["panels"][1]["id"]=p["id"]
    if defect=="mixed_legend":p["colors"]=p["colors"][::-1]
    if defect=="embed":s["embed_reference"]=True
    if defect=="bad_kind":p["kind"]="estimated_from_pixels"
    cfg.write_text(json.dumps(s));target=tmp_path/"forbidden"
    with pytest.raises(ValueError):build(cfg,target)
    assert not target.exists()


@pytest.mark.parametrize("corrupt",["cache","workbook","series_header"])
def test_independent_reopen_detects_one_sided_edits(tmp_path,corrupt):
    from io import BytesIO
    from openpyxl import load_workbook
    from lxml import etree
    ref,cfg,s=fixture(tmp_path);out=tmp_path/"out"
    build(cfg,out);deck=out/"figure.pptx";tampered=tmp_path/"desynced.pptx"
    xlsx="ppt/embeddings/Microsoft_Excel_Sheet1.xlsx";chart="ppt/charts/chart1.xml"
    with ZipFile(deck) as a, ZipFile(tampered,"w") as b:
        for i in a.infolist():
            data=a.read(i.filename)
            if corrupt=="cache" and i.filename==chart:
                node=etree.fromstring(data)
                ns={"c":"http://schemas.openxmlformats.org/drawingml/2006/chart"}
                node.xpath(".//c:ser[1]/c:yVal//c:pt[@idx='1']/c:v",namespaces=ns)[0].text="99"
                data=etree.tostring(node)
            if corrupt!="cache" and i.filename==xlsx:
                book=load_workbook(BytesIO(data))
                if corrupt=="series_header":book.active["B1"]="Wrong series"
                else:book.active["B3"]=99
                buf=BytesIO();book.save(buf);data=buf.getvalue();book.close()
            b.writestr(i,data)
    entries=[(p,*_read_table(p["table"])) for p in s["chart_figure"]["panels"]]
    with pytest.raises(ValueError,match="workbook"):verify_chart_tables(tampered,entries)


def test_chart_plan_keeps_style_policy_explicit_and_does_not_ignore_enhancement(tmp_path):
    ref,cfg,s=fixture(tmp_path)
    s["style_policy"]={"mode":"preserve"}
    cfg.write_text(json.dumps(s))
    assert plan(cfg)["backend"]=="native_chart_figure"
    target=tmp_path/"plain"
    assert build(cfg,target)["backend"]=="native_chart_figure"
    s["style_policy"]={"mode":"enhance","requested_change":"添加逼真金属高光"}
    cfg.write_text(json.dumps(s))
    forbidden=tmp_path/"unbound-enhance"
    with pytest.raises(ValueError,match="not an unbound enhancement effect"):
        build(cfg,forbidden)
    assert not forbidden.exists()


def _shared_key_encoding(path):
    """Inspect saved real geometry/paint, not the report or semantic names alone."""
    shapes=Presentation(path).slides[0].shapes
    key={}
    for sh in shapes:
        if sh.name.startswith("legend ") and ("sample" in sh.name):
            geom=sh._element.xpath("p:spPr/a:prstGeom")
            rgb=sh._element.xpath("p:spPr/a:solidFill/a:srgbClr" if geom else
                                  "p:spPr/a:ln/a:solidFill/a:srgbClr")
            dash=sh._element.xpath("p:spPr/a:ln/a:prstDash")
            assert geom or sh._element.xpath("p:spPr/a:custGeom/a:pathLst/a:path/a:lnTo")
            assert len(rgb)==1
            key[sh.name]=(geom[0].get("prst") if geom else "stroke",rgb[0].get("val"),
                          dash[0].get("val") if dash else None)
    return key


@pytest.mark.parametrize("kind,expected",[("line","stroke"),("line_symbol","stroke"),("scatter","ellipse"),("column","rect")])
def test_native_shared_keys_use_the_plot_encoding(tmp_path,kind,expected):
    ref,cfg,s=fixture(tmp_path)
    for p in s["chart_figure"]["panels"]:
        p["kind"]=kind
        if expected=="stroke":
            p["line_styles"]=["dot","dash_dot"]
            p["colors"]=["#252525","#252525"]   # authors distinguish IDs by stroke, not hue
    cfg.write_text(json.dumps(s));out=tmp_path/"out";build(cfg,out)
    deck=out/"figure.pptx";saved=Presentation(deck)
    keys=_shared_key_encoding(deck)
    labels=[q for q in saved.slides[0].shapes if q.name.endswith(" label")]
    assert len(labels)==2 and all(q._element.xpath("p:txBody/a:bodyPr")[0].get("anchor")=="ctr" for q in labels)
    for sh in (q for q in saved.slides[0].shapes if q.has_chart):
        for i,(ser,rgb) in enumerate(zip(sh.chart.series,p["colors"],strict=True)):
            rgb=rgb[1:].upper()
            xml=ser._element
            if expected=="stroke":
                dash=["sysDot","dashDot"][i]
                assert xml.xpath("./c:spPr/a:ln/a:prstDash")[0].get("val")==dash
                assert xml.xpath("./c:spPr/a:ln/a:solidFill/a:srgbClr")[0].get("val")==rgb
            else:
                dash=None
            if kind in ("scatter","line_symbol"):
                assert xml.xpath("./c:marker/c:symbol")[0].get("val")=="circle"
                assert xml.xpath("./c:marker/c:spPr/a:solidFill/a:srgbClr")[0].get("val")==rgb
            if kind=="scatter":assert xml.xpath("./c:spPr/a:ln/a:noFill")
            if kind=="column":assert xml.xpath("./c:spPr/a:solidFill/a:srgbClr")[0].get("val")==rgb
            name=f"legend {i+1} sample"
            assert keys[name]==(expected,rgb,dash)
            if kind=="line_symbol":assert keys[name+" marker"]==("ellipse",rgb,None)
    assert len(keys)==(4 if kind=="line_symbol" else 2)


def test_mixed_shared_key_only_claims_common_color(tmp_path):
    _,cfg,s=fixture(tmp_path);out=tmp_path/"out"
    report=build(cfg,out)
    assert report["shared_legend_encoding"]=="color_only"
    assert {key[0] for key in _shared_key_encoding(out/"figure.pptx").values()}=={"rect"}


@pytest.mark.parametrize("invalid",["reversed","scatter_with_dash","mixed_dash","mixed_same_color","wrong_length","unknown","unhashable"])
def test_never_guess_or_discard_declared_line_styles(tmp_path,invalid):
    _,cfg,s=fixture(tmp_path);a,b=s["chart_figure"]["panels"]
    for p in (a,b):p.update(kind="line",line_styles=["solid","dash"])
    if invalid=="reversed":b["line_styles"].reverse()
    elif invalid=="scatter_with_dash":b["kind"]="scatter"
    elif invalid in ("mixed_dash","mixed_same_color"):
        b["kind"]="column";del b["line_styles"]
        if invalid=="mixed_same_color":
            del a["line_styles"]
            for p in (a,b):p["colors"]=["#333333","#333333"]
    elif invalid=="wrong_length":a["line_styles"].pop()
    elif invalid=="unknown":a["line_styles"][0]="guess"
    elif invalid=="unhashable":a["line_styles"][0]=[]
    cfg.write_text(json.dumps(s));out=tmp_path/"bad"
    with pytest.raises(ValueError,match="line|colors"):build(cfg,out)
    assert not out.exists()
    if invalid in ("reversed","mixed_dash","mixed_same_color"):
        del s["chart_figure"]["shared_legend"];cfg.write_text(json.dumps(s))
        assert build(cfg,out)["shared_legend_encoding"] is None


def _independent_fixture(tmp_path):
    ref, cfg, spec = fixture(tmp_path)
    def source(raw):
        return dict(csv=raw, sha256=hashlib.sha256(raw.encode()).hexdigest(), provenance="synthetic")
    tables = [source("Time,Trace A\n0,7\n1,4\n0,7\n"),
              source("Time,Trace B\n0.2,8\n0.9,6\n0.9,5\n0.3,2\n0.1,4\n")]
    for p in spec["chart_figure"]["panels"]:
        del p["table"]
        p.update(kind="line", xy_tables=tables, title="Complete sweep")
    cfg.write_text(json.dumps(spec))
    return ref,cfg,spec


def test_independent_xy_native_comparison_and_scoped_edit(tmp_path):
    """The curves have reversals, a repeated X and unequal origins/counts."""
    from io import BytesIO
    from openpyxl import load_workbook
    from reference_chart_figure import _panel_tables
    ref,cfg,spec=_independent_fixture(tmp_path);out=tmp_path/"independent"
    source=cfg.read_bytes()
    assert run_request("按参考图重建可编辑PPT",sources=[ref,cfg],destination=out)["status"]=="succeeded"
    deck=out/"figure.pptx";receipt=out/"reconstruction.json"
    report=json.loads(receipt.read_text());panels=spec["chart_figure"]["panels"]
    assert report["native_workbook_readback"]["p0"]["series_rows"]==[3,5]
    assert [s["sha256"] for s in report["panels"][0]["series_sources"]]==[s["sha256"] for s in panels[0]["xy_tables"]]
    entries=[(p,*_panel_tables(p)[:2]) for p in panels]
    for shape in (s for s in Presentation(deck).slides[0].shapes if s.has_chart):
        chart=shape.chart
        assert chart.chart_title.text_frame.text=="Complete sweep"
        assert [s.name for s in chart.series]==["Trace A","Trace B"]
        # The longest cache is read first; semantic sequence and workbook order are untouched.
        assert chart.plots[0]._element.xpath("./c:ser/c:order/@val")==["1","0"]
        book=load_workbook(BytesIO(chart.part.chart_workbook.xlsx_part.blob),read_only=True)
        assert list(book.active.values)==[("Time","Trace A","Time","Trace B"),(0,7,.2,8),
            (1,4,.9,6),(0,7,.9,5),(None,None,.3,2),(None,None,.1,4)]
        book.close()
    edited=tmp_path/"edited"
    assert run_request("把所有面板和共享图例中系列“Trace B”的颜色改为#70324B",sources=[deck,receipt],destination=edited)["status"]=="succeeded"
    verify_chart_tables(edited/"figure.pptx",entries)
    with ZipFile(deck) as a, ZipFile(edited/"figure.pptx") as b:
        assert {k for k in a.namelist() if a.read(k)!=b.read(k)}=={
            "ppt/charts/chart1.xml","ppt/charts/chart2.xml","ppt/slides/slide1.xml"}
    assert cfg.read_bytes()==source


@pytest.mark.parametrize("defect",["duplicate","quantity","shared_columns","category","both","precision","column_count"])
def test_independent_xy_refuses_ambiguous_or_lossy_measurements(tmp_path,defect):
    _,cfg,spec=_independent_fixture(tmp_path);p=spec["chart_figure"]["panels"][0]
    a,b=p["xy_tables"]
    def replace(t,old,new):
        t["csv"]=t["csv"].replace(old,new);t["sha256"]=hashlib.sha256(t["csv"].encode()).hexdigest()
    if defect=="duplicate":replace(b,"Trace B","Trace A")
    if defect=="quantity":replace(b,"Time","Frequency")
    if defect=="shared_columns":p["workbook_layout"]="source_columns"
    if defect=="category":p["kind"]="column"
    if defect=="both":p["table"]=a
    if defect=="precision":replace(b,"0.2,8","1.00000000000000002,8")
    if defect=="column_count":replace(b,"Time,Trace B","Time,Trace B,Other")
    cfg.write_text(json.dumps(spec))
    with pytest.raises(ValueError):build(cfg,tmp_path/"bad")
    assert not (tmp_path/"bad").exists()


@pytest.mark.parametrize("defect",["cache","workbook","truncated_count","alias_range"])
def test_independent_xy_reopens_both_stores_and_rejects_unbound_ranges(tmp_path,defect):
    from io import BytesIO
    from lxml import etree as E
    from openpyxl import load_workbook
    from reference_chart_figure import _panel_tables
    _,cfg,spec=_independent_fixture(tmp_path);out=tmp_path/"built";build(cfg,out)
    deck=out/"figure.pptx";broken=tmp_path/"broken.pptx"
    with ZipFile(deck) as a, ZipFile(broken,"w") as b:
        for i in a.infolist():
            blob=a.read(i)
            if defect=="workbook" and i.filename=="ppt/embeddings/Microsoft_Excel_Sheet1.xlsx":
                book=load_workbook(BytesIO(blob));book.active["D5"]=987
                buf=BytesIO();book.save(buf);blob=buf.getvalue();book.close()
            elif defect!="workbook" and i.filename=="ppt/charts/chart1.xml":
                r=E.fromstring(blob);ns=r.nsmap
                second=r.xpath(".//c:ser[c:idx/@val='1']",namespaces=ns)[0]
                if defect=="cache":second.xpath("c:yVal//c:pt[@idx='3']/c:v",namespaces=ns)[0].text="987"
                if defect=="truncated_count":second.xpath("c:xVal//c:ptCount",namespaces=ns)[0].set("val","4")
                if defect=="alias_range":second.xpath("c:xVal//c:f",namespaces=ns)[0].text="Sheet1!$A$2:$A$6"
                blob=E.tostring(r)
            b.writestr(i,blob)
    entries=[(p,*_panel_tables(p)[:2]) for p in spec["chart_figure"]["panels"]]
    with pytest.raises(ValueError):verify_chart_tables(broken,entries)


def test_category_line_has_real_text_positions_and_unconnected_missing_observations(tmp_path):
    from io import BytesIO
    from openpyxl import load_workbook
    from reference_chart_figure import _read_category_table
    from pptx.enum.chart import XL_CHART_TYPE,XL_MARKER_STYLE
    import shutil,subprocess
    ref,cfg,spec=fixture(tmp_path)
    raw="Stage,Film 01,Film 02,Film 03\n01,4,2,\n02,5,,3\n03,6,4,\n"
    p={"id":"paired","mark":"","kind":"category_line","box":[.02,.02,.96,.96],
       "axes":["Stage","Strength (MPa)"],"colors":["#555555","#B25B2D","#337799"],
       "markers":["circle","diamond","square"],"legend":"hide","ranges":{"y":[0,8,2]},
       "table":{"csv":raw,"sha256":hashlib.sha256(raw.encode()).hexdigest(),"provenance":"synthetic"}}
    spec["chart_figure"]={"panels":[p]};spec["require_split"]=False
    cfg.write_text(json.dumps(spec));out=tmp_path/"paired"
    report=build(cfg,out)
    assert not report["split_editable"] and report["panels"][0]["missing_by_series"]["Film 02"]==["02"]
    assert report["panels"][0]["categories"]==["01","02","03"]
    deck=out/"figure.pptx";c=Presentation(deck).slides[0].shapes[0].chart
    assert c.chart_type==XL_CHART_TYPE.LINE_MARKERS and not c.has_legend
    assert [s.marker.style for s in c.series]==[XL_MARKER_STYLE.CIRCLE,XL_MARKER_STYLE.DIAMOND,XL_MARKER_STYLE.SQUARE]
    assert c._chartSpace.xpath(".//c:dispBlanksAs/@val")==["gap"]
    with ZipFile(deck) as z:
        assert not [n for n in z.namelist() if n.startswith("ppt/media/")]
        xlsx=next(n for n in z.namelist() if n.startswith("ppt/embeddings/"))
        book=load_workbook(BytesIO(z.read(xlsx)))
        assert list(book.active.values)==[("Stage","Film 01","Film 02","Film 03"),("01",4,2,None),("02",5,None,3),("03",6,4,None)]
        book.close()
    changed=tmp_path/"wrong.pptx"
    with ZipFile(deck) as a,ZipFile(changed,"w") as b:
        for n in a.namelist():
            data=a.read(n)
            if n==xlsx:
                book=load_workbook(BytesIO(data));book.active["C3"]=0;buf=BytesIO();book.save(buf);data=buf.getvalue();book.close()
            b.writestr(n,data)
    with pytest.raises(ValueError,match="Missing observation"):verify_chart_tables(changed,[(p,*_read_category_table(p["table"]))])
    fitz=pytest.importorskip("fitz")
    exe=shutil.which("soffice") or shutil.which("libreoffice")
    if not exe:pytest.skip("optional host-free renderer unavailable")
    subprocess.run([exe,"-env:UserInstallation="+(tmp_path/"profile").as_uri(),"--headless","--convert-to","pdf","--outdir",str(tmp_path),str(deck)],check=True,capture_output=True,timeout=120)
    with fitz.open(tmp_path/"figure.pdf") as pdf:
        page=pdf[0];drawings=page.get_drawings()
        def color(c,target):
            return c and all(abs(a-b/255)<.003 for a,b in zip(c,target))
        # The same incomplete series has observed endpoints around an empty
        # middle stage. Ensure the host did not draw a bridge or zero marker.
        for target,expected in [((178,91,45),2),((51,119,153),1)]:
            marks=[d for d in drawings if color(d["fill"],target)]
            assert len(marks)==expected
            assert not any(color(d["color"],target) and d["rect"].width>20 for d in drawings)
        lines=[d for d in drawings if color(d["color"],(85,85,85)) and d["fill"] is None and d["rect"].width>20]
        assert lines  # continuous measured series really rendered as a line


@pytest.mark.parametrize("bad",["duplicate","all_missing","nonfinite","label_formula"])
def test_category_table_rejects_ambiguous_labels_or_empty_series(bad):
    from reference_chart_figure import _read_category_table
    raw="Stage,A,B\n01,1,2\n02,3,4\n"
    if bad=="duplicate":raw=raw.replace("02,3","01,3")
    if bad=="all_missing":raw=raw.replace(",2\n",",\n").replace(",4\n",",\n")
    if bad=="nonfinite":raw=raw.replace(",4\n",",NaN\n")
    if bad=="label_formula":raw=raw.replace("01,1","=1+1,1")
    with pytest.raises(ValueError):_read_category_table({"csv":raw,"sha256":hashlib.sha256(raw.encode()).hexdigest(),"provenance":"synthetic"})


def _marker_mixture(root):
    ref,cfg,s=fixture(root);p=s["chart_figure"]["panels"][0]
    def table(text):
        return {"csv":text,"sha256":hashlib.sha256(text.encode()).hexdigest(),"provenance":"synthetic"}
    del p["table"];p.update(box=[.01,.01,.98,.98],axes=["Density (m⁻³)","Response"],xy_tables=[
        table("n,Prediction\n1e17,3\n1e18,7\n1e19,2\n"),table("n,Measured\n3e18,6\n")],
        xy_marker_only={"Measured":{"symbol":"diamond","legend":False}},log_axes={"x":[1e17,1e19]})
    s["chart_figure"]={"panels":[p],"native_legend":"top_right"}
    cfg.write_text(json.dumps(s));return ref,cfg,s,p


def test_model_and_single_observation_remain_distinct_native_series(tmp_path):
    from reference_chart_figure import chart_plan,_panel_tables
    from pptx.enum.chart import XL_LEGEND_POSITION,XL_MARKER_STYLE
    ref,cfg,s,p=_marker_mixture(tmp_path);out=tmp_path/"deliver"
    r=run_request("按参考图重建可编辑 PPT；预测曲线，实测点不连线。",sources=[ref,cfg],destination=out)
    assert r['status']=='succeeded',r
    f=out/'figure.pptx';chart=next(sh.chart for sh in Presentation(f).slides[0].shapes if sh.has_chart)
    series=chart.series[1];assert list(series.values)==[6] and series.marker.style==XL_MARKER_STYLE.DIAMOND
    assert series._element.xpath('./c:xVal/c:numRef/c:f/text()')==['Sheet1!$C$2']
    assert chart.legend.position==XL_LEGEND_POSITION.CORNER and chart.legend.include_in_layout
    assert chart._chartSpace.xpath('.//c:legendEntry[c:delete[@val="1"]]/c:idx/@val')==['1']
    assert chart.category_axis.tick_labels.number_format=='0.###E+00'
    for defect in ('bridge','key','marker'):
        pres=Presentation(f);ch=next(sh.chart for sh in pres.slides[0].shapes if sh.has_chart);ser=ch.series[1]
        if defect=='bridge':ser.format.line.color.rgb=__import__('pptx').dml.color.RGBColor.from_string('912637')
        elif defect=='key':
            node=ch.legend._element.xpath('./c:legendEntry')[0];node.getparent().remove(node)
        else:ser.marker.style=XL_MARKER_STYLE.NONE
        bad=tmp_path/(defect+'.pptx');pres.save(bad);head,data,_=_panel_tables(p)
        with pytest.raises(ValueError):verify_chart_tables(bad,[(p,head,data)])


@pytest.mark.parametrize("wrong",["unknown","ambiguous","default_single","scatter","other glyph","all hidden","shared","dash","false string"])
def test_marker_roles_never_imply_data_or_unbound_key(tmp_path,wrong):
    ref,cfg,s,p=_marker_mixture(tmp_path);roles=p["xy_marker_only"]
    if wrong=='unknown':roles['Other']=roles.pop('Measured')
    elif wrong=='ambiguous':p['xy_marker_only']={}
    elif wrong=='default_single':del p['xy_marker_only']
    elif wrong=='scatter':p['kind']='scatter'
    elif wrong=='other glyph':roles['Measured']['symbol']='hexagon'
    elif wrong=='all hidden':roles['Prediction']=dict(roles['Measured'])
    elif wrong=='shared':s['chart_figure']['shared_legend']=[.2,.01,.4,.04]
    elif wrong=='dash':p['line_styles']=['solid','dash']
    else:roles['Measured']['legend']='false'
    cfg.write_text(json.dumps(s))
    with pytest.raises(ValueError):build(cfg,tmp_path/'bad')
    assert not (tmp_path/'bad').exists()


@pytest.mark.parametrize("reverse",[False,True])
def test_original_table_is_not_a_visual_plan_or_pixel_data(tmp_path,reverse):
    from scientific_ppt import plan_request
    ref,_,_=fixture(tmp_path);table=tmp_path/'source.csv';table.write_text('X,Y\n1,2\n3,4\n')
    sources=([table,ref] if reverse else [ref,table]);q="按这张参考图重建可编辑 PPT；只用原表数值，不从像素估算实验点。"
    b=plan_request(q,sources=sources)['source_binding'];assert b['source_roles']=={
        'visual_reference':ref.name,'quantitative_source':table.name,'mapping_verified':False,'next':b['source_roles']['next']}
    out=tmp_path/'bad';assert run_request(q,sources=sources,destination=out)['status']=='needs_input' and not out.exists()


def test_mixed_series_physical_order_cannot_silently_change_legend_membership(tmp_path):
    from reference_chart_figure import _panel_tables,verify_chart_tables
    ref,cfg,s,p=_marker_mixture(tmp_path)
    def table(raw):
        return dict(csv=raw,sha256=hashlib.sha256(raw.encode()).hexdigest(),provenance="synthetic")
    p['xy_tables'].insert(1,table("n,Shown\n4e17,5\n"))
    p['xy_tables'].insert(2,table("n,Trace B\n4e17,4\n5e17,3\n"))
    p['xy_marker_only']['Shown']={"symbol":"square","legend":True};p['colors']=['#32548F','#98A141','#674293','#916214']
    cfg.write_text(json.dumps(s));out=tmp_path/'good';build(cfg,out)
    ppt=Presentation(out/'figure.pptx');ch=next(sh.chart for sh in ppt.slides[0].shapes if sh.has_chart)
    assert [s.find('c:idx',s.nsmap).get('val') for s in ch.plots[0]._element.xpath('./c:ser')]==['0','1','2','3']
    assert ch.legend._element.xpath('./c:legendEntry/c:idx/@val')==['3']
    nodes=ch.plots[0]._element.xpath('./c:ser');nodes[1].addprevious(nodes[2]);changed=tmp_path/'bad-legend.pptx';ppt.save(changed)
    head,rows,_=_panel_tables(p)
    with pytest.raises(ValueError,match="order"):verify_chart_tables(changed,[(p,head,rows)])
    p['xy_tables'][0],p['xy_tables'][1]=p['xy_tables'][1],p['xy_tables'][0];cfg.write_text(json.dumps(s))
    with pytest.raises(ValueError,match="longest"):build(cfg,tmp_path/'unsafe-order')
    assert not (tmp_path/'unsafe-order').exists()
