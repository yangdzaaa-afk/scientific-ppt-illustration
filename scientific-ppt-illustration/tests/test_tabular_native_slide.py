# SPDX-License-Identifier: MIT
"""A table of observations or edges is not a source image; authoring needs explicit bindings."""
import hashlib
import json
from pathlib import Path
import sys
from zipfile import ZipFile
from xml.etree import ElementTree as ET

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from scientific_ppt import plan_request, run_request
from tabular_slide import APPROVE

Q = "Make an editable PowerPoint chart. Keep the nonuniform spacing quantitative and the quoted Results."
E = "For our methods, make an editable PowerPoint feedback diagram; Reference is the set point."
C = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"


def sources(folder):
    csv = folder / "table.csv"
    csv.write_bytes(b"Energy,Front,Rear\r\n9,11,31\r\n3,12,32\r\n3,13,33\r\n1.5,14,34\r\n")
    plan = folder / "author.json"
    spec = dict(source_sha256=hashlib.sha256(csv.read_bytes()).hexdigest(), x="Energy",
                series=["Front", "Rear"], axes=["Energy (eV)", "Signal (mV)"],
                title="Excitation response", text="Two observations at 3 eV.")
    plan.write_text(json.dumps({"native_xy_slide": spec}))
    return csv,plan,spec


@pytest.mark.parametrize("req,header,body,mode",[(Q,"t,A,B","0,1,2\n0.5,3,4","xy"),
    ("使用原始CSV数据生成一页原生可编辑的XY散点图","elapsed,A,B","0,1,3\n0.1,2,4","xy"),
    (E,"from,to,meaning","Reference,Mixer,set point\nMixer,Meter,output\nMeter,Mixer,feedback","edges")])
def test_freeform_reads_source_schema_not_an_image_bundle(tmp_path,req,header,body,mode):
    src=tmp_path/"raw.csv";src.write_text(header+"\n"+body+"\n")
    p=plan_request(req,sources=[src]);b=p["source_binding"]
    assert b["mode"]=="tabular_"+mode and b["state"]=="needs_input"
    assert b["parameters"]["headers"]==header.split(",") and b["parameters"]["rows"]==len(body.splitlines())
    assert ("Scene IR" if mode=="edges" else "native_xy_slide") in b["input_issue"]
    out=tmp_path/"out.pptx"
    assert run_request(req,sources=[src],destination=out)["status"]=="needs_input" and not out.exists()


def test_authorized_xy_uses_original_header_order_one_x_and_all_observations(tmp_path):
    csv,plan,_=sources(tmp_path);output=tmp_path/"figure.pptx"
    assert run_request(APPROVE,sources=[plan,csv],destination=output)["status"]=="succeeded"
    with ZipFile(output) as z:
        root=ET.fromstring(z.read("ppt/charts/chart1.xml"))
        series=root.findall(".//"+C+"scatterChart/"+C+"ser")
        assert len(series)==2 and len(root.findall(".//"+C+"valAx"))==2
        for i,s in enumerate(series):
            for part,col,expected in [("xVal","A",[9,3,3,1.5]),("yVal","BC"[i],[v+20*i for v in [11,12,13,14]])]:
                ref=s.find(C+part+"/"+C+"numRef")
                assert ref.findtext(C+"f")==f"Sheet1!${col}$2:${col}$5"
                assert [float(v.text) for v in ref.findall(".//"+C+"pt/"+C+"v")]==expected
    assert len(list(tmp_path.glob("*.pptx")))==1


@pytest.mark.parametrize("issue",["hash","order","duplicate-key","read-only","extra","duplicate-attachment","nonfinite","additional-ops","missing-csv","no-input","extra-csv"])
def test_no_delivery_for_unbound_or_extra_scope(tmp_path,issue):
    csv,plan,spec=sources(tmp_path);q=APPROVE;paths=[csv,plan];kw={}
    if issue=="hash":spec["source_sha256"]="0"*64
    if issue=="order":spec["series"].reverse()
    if issue in ("hash","order"):plan.write_text(json.dumps({"native_xy_slide":spec}))
    if issue=="duplicate-key":plan.write_text(plan.read_text().replace('"x":','"x":"Other","x":'))
    if issue=="extra":q+=" Also add a regression curve."
    if issue=="read-only":q="Do not create an editable PowerPoint XY scatter chart."
    if issue=="duplicate-attachment":paths+=[csv]
    if issue=="missing-csv":paths=[plan]
    if issue=="no-input":paths=[]
    if issue=="extra-csv":
        second=tmp_path/"another.csv";second.write_bytes(csv.read_bytes());paths+=[second]
    if issue=="nonfinite":csv.write_text("t,A,B\n0,1,2\n1,NaN,4\n")
    if issue=="additional-ops":kw["operations"]=[{"slide":1,"shape_id":1}]
    out=tmp_path/"no.pptx"
    assert run_request(q,sources=paths,destination=out,**kw)["status"]=="needs_input"
    assert not out.exists()


@pytest.mark.parametrize("statement",["We have no reference image.","No reference image was attached.","未提供参考图。",""])
def test_absence_statement_does_not_turn_directed_edges_into_a_redraw(tmp_path,statement):
    src=tmp_path/"relations.csv"; src.write_text("from,to,meaning\nSampling,Review,inspection\nReview,Archive,filing\n")
    q="Make an editable PowerPoint diagram. Use the directed relations in the CSV with their exact labels. "+statement
    p=plan_request(q,sources=[src]);b=p["source_binding"]
    assert b["mode"]=="tabular_edges" and b["parameters"]["rows"]==2 and "Scene IR" in b["input_issue"]
    out=tmp_path/"no.pptx"
    assert run_request(q,sources=[src],destination=out)["status"]=="needs_input" and not out.exists()


@pytest.mark.parametrize("raw",["set,A,B\n1,2,3\n4,5,6\n","lot,lab,score\nred,N,12\nblue,M,21\n"])
def test_chart_request_does_not_assign_axes_by_numeric_appearance(tmp_path,raw):
    src=tmp_path/"unknown.csv";src.write_text(raw)
    q="Make an editable PowerPoint chart from this table. Some labels were changed and units are unknown."
    p=plan_request(q,sources=[src]);b=p["source_binding"]
    assert b["mode"]=="tabular_chart" and b["executor"] is None and b["state"]=="needs_input"
    assert b["parameters"]["headers"]==raw.splitlines()[0].split(",") and b["parameters"]["rows"]==2
    assert all(x in b["input_issue"] for x in ["dimensionless","sample identifier","share an axis","comparison"])
    out=tmp_path/"no.pptx"
    assert run_request(q,sources=[src],destination=out)["status"]=="needs_input" and not out.exists()


def test_absence_cannot_erase_separate_real_visual_or_host_request(tmp_path):
    from tabular_slide import intent
    src=tmp_path/"edges.csv";src.write_text("from,to,meaning\nA,B,feeds\n")
    q="Use the directed edges for an editable PowerPoint diagram. We have no reference image. "
    for t in ["But reconstruct a reference figure.", "Redraw the screenshot.", "Do this in Origin."]:
        assert intent(q+t,[src]) is None
    assert intent(q,[src,tmp_path/"actual.png"]) is None
    for q in ["Only check this table; do not make an editable PowerPoint chart.",
              "只读检查这张表，不要生成一页可编辑 PPT 图表。"]:
        b=plan_request(q,sources=[src])["source_binding"]
        assert "no slide will be written" in b["input_issue"]

def precision_sources(folder, xs, control, heated):
    import csv
    data=folder/'detector.csv';plan=folder/'confirmed.json'
    header=['Acquisition (ns)','A, 25 °C (pA)','B, 65 °C (pA)']
    with data.open('w',newline='',encoding='utf8') as stream:
        writer=csv.writer(stream);writer.writerow(header);writer.writerows(zip(xs,control,heated,strict=True))
    plan.write_text(json.dumps({'native_xy_slide':dict(source_sha256=hashlib.sha256(data.read_bytes()).hexdigest(),
        x=header[0],series=header[1:],axes=['Time (ns)','Current (pA)'],title='Two conditions',text='')}))
    return [data,plan]


@pytest.mark.parametrize('loses,x,a,b,reason',[
    ('X-in-source',['1735000000000000000','1735000000000000001','1735000000000000002'],
     ['3','6','9'],['21','11','31'],'distinct measured'),
    ('X-in-workbook',['1','1.0000000000000002','1.0000000000000004'],
     ['3','6','9'],['21','11','31'],'workbook'),
    # Independent response columns, not merely a duplicate inside one series.
    ('Y-in-source',['1','2','3'],['80000000000000000']*3,['80000000000000001']*3,'distinct measured'),
    ('Y-in-workbook',['1','2','3'],['1.0000000000000002']*3,['1.0000000000000004']*3,'workbook'),
    ('nonzero-underflow',['1','2','3'],['-1e-400']*3,['3','4','5'],'underflow'),
])
def test_distinct_observations_never_published_on_top_of_each_other(tmp_path,loses,x,a,b,reason):
    inputs=precision_sources(tmp_path,x,a,b);original=[p.read_bytes() for p in inputs];dest=tmp_path/'none.pptx'
    state=run_request(APPROVE,sources=inputs,destination=dest)
    assert state['status']!='succeeded' and not dest.exists()
    assert reason in json.dumps(state,ensure_ascii=False) and [p.read_bytes() for p in inputs]==original

@pytest.mark.parametrize('xs',[
    ['1735000000000000000','1735000000001280000','1735000000002560000'],
    ['0','1.0','10e-1'],  # intentional repeat; two Y records at the same X
    ['0','1','2'],       # explicitly supplied *relative* timeline; never auto-derived
    ['3e-24','-1e-24','0'], # signed, decreasing/increasing tiny data; no absolute epsilon
])
def test_real_native_workbook_keeps_source_identities_rows_and_responses(tmp_path,xs):
    from decimal import Decimal
    from io import BytesIO
    from openpyxl import load_workbook
    from pptx import Presentation
    a=['-.125','0.25','0.25'];b=['6e-27','-9e-27','1e-26']
    inputs=precision_sources(tmp_path,xs,a,b);original=[p.read_bytes() for p in inputs];dest=tmp_path/'actual.pptx'
    state=run_request(APPROVE,sources=inputs,destination=dest)
    assert state['status']=='succeeded' and [p.read_bytes() for p in inputs]==original
    with ZipFile(dest) as z:
        charts=[n for n in z.namelist() if n.startswith('ppt/charts/') and n.endswith('.xml')]
        books=[n for n in z.namelist() if n.startswith('ppt/embeddings/')]
        assert len(charts)==len(books)==1 and books[0].endswith('.xlsx')
        book=load_workbook(BytesIO(z.read(books[0])),read_only=True,data_only=False)
        table=list(book.active.values);book.close()
        assert table[0]==('Acquisition (ns)','A, 25 °C (pA)','B, 65 °C (pA)')
        want=[tuple(map(Decimal,row)) for row in zip(xs,a,b,strict=True)]
        assert [tuple(Decimal(str(v)) for v in row) for row in table[1:]]==want
        series=ET.fromstring(z.read(charts[0])).findall('.//'+C+'scatterChart/'+C+'ser')
        for j,ser in enumerate(series):
            for role,k,col in [('xVal',0,'A'),('yVal',j+1,'BC'[j])]:
                node=ser.find(C+role+'/'+C+'numRef')
                assert node.findtext(C+'f')==f'Sheet1!${col}$2:${col}$4'
                assert [Decimal(v.text) for v in node.findall('.//'+C+'pt/'+C+'v')]==[r[k] for r in want]
    assert [s.name for s in next(s.chart for s in Presentation(dest).slides[0].shapes if s.has_chart).series]==list(table[0][1:])

@pytest.mark.parametrize('alter',['workbook','cache'])
def test_tiny_signal_changed_to_zero_cannot_pass_real_package_readback(tmp_path,alter):
    from io import BytesIO
    from openpyxl import load_workbook
    from reference_chart_figure import verify_chart_tables
    files=precision_sources(tmp_path,['1','3','2'],['-3e-25','6e-25','0'],['1e-25','2e-25','3e-25'])
    fresh=tmp_path/'confirmed.pptx';assert run_request(APPROVE,sources=files,destination=fresh)['status']=='succeeded'
    damaged=tmp_path/'desynced.pptx'
    with ZipFile(fresh) as old, ZipFile(damaged,'w') as out:
        for entry in old.infolist():
            data=old.read(entry)
            if alter=='workbook' and entry.filename.startswith('ppt/embeddings/'):
                book=load_workbook(BytesIO(data));book.active['B2']=0
                buf=BytesIO();book.save(buf);book.close();data=buf.getvalue()
            elif alter=='cache' and entry.filename=='ppt/charts/chart1.xml':
                chart=ET.fromstring(data)
                node=chart.find('.//'+C+'ser/'+C+'yVal/'+C+'numRef/'+C+"numCache/"+C+"pt[@idx='0']/"+C+'v')
                assert float(node.text)==-3e-25;node.text='0';data=ET.tostring(chart,encoding='utf-8')
            out.writestr(entry,data)
    header=['Acquisition (ns)','A, 25 °C (pA)','B, 65 °C (pA)']
    entries=[(dict(id='Measured observations',kind='scatter',workbook_layout='source_columns'),header,
              [[1.,-3e-25,1e-25],[3.,6e-25,2e-25],[2.,0.,3e-25]])]
    with pytest.raises(ValueError,match='workbook|cache'):verify_chart_tables(damaged,entries)


def test_reviewed_numeric_xy_does_not_directly_require_numpy(tmp_path, monkeypatch):
    """The shared-X writer iterates source rows; converting them to an array buys nothing."""
    import builtins
    original = builtins.__import__
    def reject_direct_array(name, globals=None, locals=None, fromlist=(), level=0):
        if name == "numpy" and (globals or {}).get("__name__") == "tabular_slide":
            raise ModuleNotFoundError("No module named 'numpy'", name="numpy")
        return original(name, globals, locals, fromlist, level)
    monkeypatch.setattr(builtins, "__import__", reject_direct_array)
    source, plan, _ = sources(tmp_path)
    out=tmp_path/"shared-x.pptx"
    result=run_request(APPROVE, sources=[plan,source], destination=out)
    assert result["status"]=="succeeded" and out.is_file()
