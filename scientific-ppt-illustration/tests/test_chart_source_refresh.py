# SPDX-License-Identifier: MIT
"""A correction to one library-issued XY series, not a chart rebuilt from a CSV."""
from hashlib import sha256
from io import BytesIO
import json, sys
from pathlib import Path
from zipfile import ZipFile

from lxml import etree as E
from openpyxl import load_workbook
from PIL import Image
from pptx import Presentation
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from scientific_ppt import main, run_request

Q = '用修订 CSV 只更新面板“north”中系列“Trace δ”的 Y 数据。'
EN = 'Update only the Y data of series "Trace δ" in panel "north" from the revised CSV.'
H = "Coordinate (mm),Trace α,Trace δ,Trace θ\r\n"
OLD = H + "0,4,4,7\r\n1.5,9,9,10\r\n1.5,6,6,12\r\n3,5,5,14\r\n"
NEW = OLD.replace("1.5,9,9,10", "1.5,9,13.25,10").replace("3,5,5,14", "3,5,0,14")
OTHER = OLD.replace("1.5,9,9,10", "1.5,9,8,10")
C = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
W = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
digest = lambda b: sha256(b).hexdigest()


def inputs(folder, layout=True, y_range=None, neighbor=OTHER):
    ref=folder/"guide.png";Image.new("RGB",(720,360),"#eeeded").save(ref)
    cfg=folder/"plan.json";spec={"source":ref.name,"sha256":digest(ref.read_bytes()),"delivery_mode":"Native","visual_review":False,"chart_figure":{"panels":[],"shared_legend":[.2,.01,.6,.1]}}
    for i,(key,s) in enumerate([("south",neighbor),("north",OLD)]):
        p={"id":key,"mark":"ab"[i],"kind":"line_symbol","box":[.02+.50*i,.14,.46,.82],"axes":["Coordinate (mm)","Response (mV)"],
           "colors":["#3377A1","#943D52","#388468"],"line_styles":["dot","dash","solid"],
           "table":{"csv":s,"sha256":digest(s.encode()),"provenance":"synthetic"}}
        if y_range is not None:p["ranges"]={"y":y_range}
        if layout:p["workbook_layout"]="source_columns"
        spec["chart_figure"]["panels"].append(p)
    if neighbor!=OTHER:spec["chart_figure"].pop("shared_legend")  # different labels cannot share a detached key
    cfg.write_text(json.dumps(spec));out=folder/"issued"
    assert run_request("按参考图重建可编辑 PPT",sources=[ref,cfg],destination=out)["status"]=="succeeded"
    old=folder/"z.csv";rev=folder/"a.csv"
    old.write_bytes(OLD.encode());rev.write_bytes(NEW.encode())
    return [rev,out/"figure.pptx",old,out/"reconstruction.json"]


def xml(b):return E.fromstring(b)
def canonical(n):return E.tostring(n,method="c14n")
def parts(blob):
    with ZipFile(BytesIO(blob)) as z:return {k:z.read(k) for k in z.namelist()}
def changed(a,b):
    assert list(a)==list(b)
    return {k for k in a if a[k]!=b[k]}


def inspect_result(src,out):
    before,after=parts(src[1].read_bytes()),parts((out/"figure.pptx").read_bytes())
    p=Presentation(out/"figure.pptx");sh=next(s for s in p.slides[0].shapes if s.name=="north")
    chart=sh.chart;wb=chart.part.chart_workbook.xlsx_part
    cp,bp,sp=[str(part.partname).lstrip("/") for part in (chart.part,wb,p.slides[0].part)]
    assert changed(before,after)=={cp,bp,sp}
    tree=xml(before[cp]);target=list(tree.iter(C+"ser"))[1]
    for i,t in [(1,"13.25"),(3,"0")]:target.find(f"{C}yVal/{C}numRef/{C}numCache/{C}pt[@idx='{i}']/{C}v").text=t
    assert canonical(tree)==canonical(xml(after[cp]))
    wb1,wb2=parts(before[bp]),parts(after[bp]);assert changed(wb1,wb2)=={"xl/worksheets/sheet1.xml"}
    tree=xml(wb1["xl/worksheets/sheet1.xml"])
    for addr,t in [("C3","13.25"),("C5","0")]:tree.find(f".//{W}c[@r='{addr}']/{W}v").text=t
    assert canonical(tree)==canonical(xml(wb2["xl/worksheets/sheet1.xml"]))
    tree=xml(before[sp]);node,=[n for n in tree.iter() if n.tag.endswith("}metadata") and '"id": "north"' in str(n.text)]
    node.text=node.text.replace(digest(OLD.encode()),digest(NEW.encode()))
    assert canonical(tree)==canonical(xml(after[sp]))
    assert [list(s.values) for s in chart.series]==[[4,9,6,5],[4,13.25,6,0],[7,10,12,14]]
    wb=load_workbook(BytesIO(wb.blob));assert list(wb.active.values)==[tuple(H.strip().split(",")),(0,4,4,7),(1.5,9,13.25,10),(1.5,6,6,12),(3,5,0,14)];wb.close()
    report=json.loads((out/"reconstruction.json").read_bytes())
    r=report["chart_source_refresh"];assert (r["panel_id"],r["shape_id"],r["slide_id"],r["series"],r["changed_points"])==("north",sh.shape_id,p.slides[0].slide_id,"Trace δ",2)
    assert (r["before_table_sha256"],r["after_table_sha256"])==(digest(OLD.encode()),digest(NEW.encode()))
    assert r["series_column"]=="C" and report["panels"][1]["provenance"]=="provided"
    assert report["figure_sha256"]==digest((out/"figure.pptx").read_bytes()) and report["visual_validation"]=="not_run"
    return report


def test_cli_refresh_and_reopen(tmp_path,capsys):
    src=inputs(tmp_path);original=[f.read_bytes() for f in src];out=tmp_path/"next"
    main(["--request",Q,*[x for f in src for x in ("--source",str(f))],"--execute","--output",str(out),"--brief"])
    result=json.loads(capsys.readouterr().out)
    assert result["status"]=="succeeded",result
    inspect_result(src,out);assert [f.read_bytes() for f in src]==original


@pytest.mark.parametrize("case",["stale","cache","workbook","formula","chart-alias","book-alias","semantic-alias","fixed-axis","wrong-cache-index","protected-sheet","locked-frame","two-y-definitions"])
def test_independent_source_binds_native_object_and_cells_before_writing(tmp_path,case):
    from edit_native import _identity,_metadata,set_semantic_metadata
    from pptx.opc.constants import RELATIONSHIP_TYPE as RT
    src=inputs(tmp_path);p=Presentation(src[1]);sh=[s for s in p.slides[0].shapes if s.has_chart]
    target,neighbor=sh[1].chart,sh[0].chart
    if case in ("cache","stale"):target.series[1]._element.xpath("c:yVal/c:numRef/c:numCache/c:pt/c:v")[0].text='17'
    if case=="two-y-definitions":E.SubElement(E.SubElement(target.series[1]._element,C+"yVal"),C+"numLit")
    if case=="formula":
        # Values of B and C initially coincide; comparing only numbers would update the wrong column.
        target.series[1]._element.xpath("c:yVal/c:numRef/c:f")[0].text=target.series[0]._element.xpath("c:yVal/c:numRef/c:f")[0].text
    if case=="locked-frame":sh[1]._element.xpath(".//a:graphicFrameLocks")[0].set("noSelect","1")
    if case in ("workbook","protected-sheet"):
        wp=target.part.chart_workbook.xlsx_part;book=load_workbook(BytesIO(wp.blob));
        if case=="workbook":book.active["C3"]=17
        else:book.active.protection.sheet=True
        stream=BytesIO();book.save(stream);book.close();wp._blob=stream.getvalue()
    if case=="chart-alias":
        sh[0]._element.xpath(".//c:chart")[0].set("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id",sh[1]._element.xpath(".//c:chart/@r:id")[0])
    if case=="book-alias":
        r=neighbor.part.relate_to(target.part.chart_workbook.xlsx_part,RT.PACKAGE)
        neighbor.part._element.xpath(".//c:externalData")[0].set("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id",r)
    if case=="semantic-alias":
        set_semantic_metadata(sh[0],dict(_metadata(_identity(sh[0]._element)),id="north"))
    if case=="fixed-axis":target.value_axis.maximum_scale=12
    if case=="wrong-cache-index":target.series[1]._element.xpath("c:yVal/c:numRef/c:numCache/c:pt")[0].set("idx","1")
    p.save(src[1]);r=json.loads(src[3].read_bytes())
    if case!="stale":r["figure_sha256"]=digest(src[1].read_bytes());src[3].write_text(json.dumps(r))
    original=[f.read_bytes() for f in src];out=tmp_path/"no"
    assert run_request(Q,sources=src,destination=out)["status"]=="needs_input"
    assert not out.exists() and [f.read_bytes() for f in src]==original


@pytest.mark.parametrize("case",["missing-original","other-baseline","no-change","more-sources","repeated","no-layout",
    "x","other-y","overprecision","row","order","missing-y","dup-header","negated","extra","quoted","host","renderer","assembly","operations","duplicate-report"])
def test_only_one_directly_authorized_change_to_the_full_source_table(tmp_path,case):
    src=inputs(tmp_path,layout=case!="no-layout");out=tmp_path/"no";q=Q;options={}
    if case=="missing-original":src.pop(2)
    if case=="other-baseline":src[2].write_bytes(OTHER.encode())
    if case=="no-change":src[0].write_bytes(OLD.encode())
    if case=="more-sources":extra=tmp_path/"additional.csv";extra.write_bytes(OLD.encode());src.append(extra)
    if case=="repeated":src.append(src[0])
    if case=="x":src[0].write_bytes(NEW.replace("1.5,9","1.4,9").encode())
    if case=="other-y":src[0].write_bytes(NEW.replace("9,13.25,10","9,13.25,11").encode())
    if case=="overprecision":src[0].write_bytes(NEW.replace("13.25","13.25000000000000001").encode())
    if case=="row":src[0].write_bytes((NEW+"3,2,6,10\r\n").encode())
    if case=="order":src[0].write_bytes(NEW.replace("Trace α,Trace δ","Trace δ,Trace α").encode())
    if case=="missing-y":q=q.replace("Trace δ","Trace β")
    if case=="dup-header":src[0].write_bytes(NEW.replace("Trace α","Trace δ").encode())
    if case=="negated":q="不要"+q
    if case=="extra":q+="同时更新正文和 SI。"
    if case=="quoted":q="仅检查说明：『"+q+"』，不要输出图。"
    if case=="renderer":options["renderer"]="powerpoint"
    if case=="assembly":options["assemble"]=True
    if case=="host":options["allow_host"]=True
    if case=="operations":options["operations"]=[{"slide":1,"shape_id":2,"move_mm":[1,0]}]
    if case=="duplicate-report":
        txt=src[3].read_text();src[3].write_text('{"backend":"native_chart_figure",'+txt.lstrip()[1:])
    original=[f.read_bytes() for f in src]
    assert run_request(q,sources=src,destination=out,**options)["status"]=="needs_input"
    assert not out.exists() and [f.read_bytes() for f in src]==original


def test_english_next_revision_and_independent_shared_key_edit(tmp_path):
    src=inputs(tmp_path);first=tmp_path/"first"
    assert run_request(EN,sources=src[::-1],destination=first)["status"]=="succeeded"
    inspect_result(src,first)
    newer=tmp_path/"newer.csv";newer.write_bytes(NEW.replace("13.25","13.5").encode())
    current=[first/"reconstruction.json",newer,first/"figure.pptx",src[0]]
    assert run_request(Q,sources=current,destination=tmp_path/"second")["status"]=="succeeded"
    assert run_request(Q,sources=[*current[:3],src[2]],destination=tmp_path/"old")["status"]=="needs_input"
    styled=tmp_path/"restyled"
    assert run_request('把所有面板和共享图例中系列“Trace δ”的颜色改为#550088。',
        sources=[first/"reconstruction.json",first/"figure.pptx"],destination=styled)["status"]=="succeeded"
    assert all(parts((styled/"figure.pptx").read_bytes())[k]==v for k,v in parts((first/"figure.pptx").read_bytes()).items() if k.startswith("ppt/embeddings/"))


def test_registration_requires_review_before_propagating_a_real_csv_correction(tmp_path,capsys):
    from docx import Document
    from paper_series import register
    src=inputs(tmp_path);working=tmp_path/"working.pptx";working.write_bytes(src[1].read_bytes())
    def save(name,obj):
        p=tmp_path/name;p.write_text(json.dumps(obj));return p
    docs={}
    for role in ("main","si"):
        name=role+".docx";d=Document();d.add_picture(str(tmp_path/"guide.png"))._inline.docPr.name="bound picture";d.save(tmp_path/name)
        docs[name]={"source":name,"role":role,"image":{"name":"bound picture"}}
    registry=tmp_path/"series.json"
    register(save("recipe.json",{"base":working.name,"slide":1,"panels":{k:{"name":k,"label":k+" / panel mark"} for k in ("south","north")},"documents":docs}),registry)
    out=tmp_path/"revised";assert run_request(EN,sources=src,destination=out)["status"]=="succeeded"
    working.write_bytes((out/"figure.pptx").read_bytes())  # separate proposed copy, not the issued original
    unchanged={n:(tmp_path/n).read_bytes() for n in [*docs,registry.name]}
    bindings=save("bindings.json",{"sources":{"data":src[0].name},"objects":{"curve":{"inputs":["data"]}},"documents":{k:{"source":k} for k in docs}})
    audit=save("audit.json",{"series":registry.name,"bindings":bindings.name,"ppt":{"before":str(src[1]),"after":working.name},"word":{"before":"main.docx","after":"main.docx"}})
    main(["--brief","--execute","--request","合并系列绑定、Word 版本和 PPT 版本的论文级审计","--source",str(audit)])
    detected=json.loads(capsys.readouterr().out)["result"]["metadata"]["report"]["checks"]["series"]["detected"]
    one,=[row for row in detected if row["field"]=="native_chart_source_changed"]
    receipt=json.loads((out/"reconstruction.json").read_bytes())["chart_source_refresh"]
    assert (one["panel"],one["slide_id"],one["shape_id"])==(receipt["panel_id"],receipt["slide_id"],receipt["shape_id"])
    assert set(one["components"])=={"definition","series_data","workbook"}
    assert {r["role"] for r in one["registered_word_images_for_review"]}=={"main","si"}
    blocked=tmp_path/"not-written"
    result=run_request("把正文、SI 和 PPT 的图稿修改同步起来",sources=[registry,save("update.json",{})],allow_host=True,destination=blocked)
    assert result["status"]!="succeeded" and not blocked.exists()
    assert all((tmp_path/n).read_bytes()==b for n,b in unchanged.items())


def test_existing_output_and_duplicate_registered_panel_refused(tmp_path):
    src=inputs(tmp_path);dest=tmp_path/"exists";dest.mkdir();(dest/"keep.txt").write_text("KEEP")
    assert run_request(Q,sources=src,destination=dest)["status"]!="succeeded" and list(dest.iterdir())==[dest/"keep.txt"]
    rep=json.loads(src[3].read_bytes());rep["panels"][0]["id"]="north";src[3].write_text(json.dumps(rep))
    assert run_request(Q,sources=src,destination=tmp_path/"not-written")["status"]=="needs_input"
    assert not (tmp_path/"not-written").exists()

@pytest.mark.parametrize("y_range", [None, [0,150,25]])
def test_review_separates_saved_y_bounds_from_rendered_trace_positions(tmp_path,capsys,y_range):
    src=inputs(tmp_path,y_range=y_range)
    args=["--request",EN,"--brief",*[x for f in src for x in ("--source",str(f))]]
    main(args);plan=json.loads(capsys.readouterr().out)
    bound=plan["source_binding"]["saved_y_bounds"]
    assert {k:float(v) if v is not None else None for k,v in bound.items()}==dict(
        min=None if y_range is None else 0, max=None if y_range is None else 150)
    assert "values" in plan["boundary"] and "Automatic Y bounds" in plan["boundary"]
    main([*args,"--execute","--output",str(tmp_path/"revised")])
    result=json.loads(capsys.readouterr().out)["result"]["metadata"]["report"]
    receipt=json.loads((tmp_path/"revised"/"reconstruction.json").read_bytes())
    assert result["chart_source_refresh"]["saved_y_bounds"]==receipt["chart_source_refresh"]["saved_y_bounds"]==bound
    assert "all curves" in receipt["review_required"][0] and result["visual_validation"]=="not_run"


def test_one_reviewed_series_can_be_refreshed_without_an_invented_peer(tmp_path):
    from decimal import Decimal
    # Three passes over the recorded stage positions: the second X=3 reading
    # changes. Row ordering, not a deduplicated/sorted X lookup, is authoritative.
    prefix='"Stage, mm",Voltage (V)\r\n'
    raw=prefix+'5,0.15\r\n3,0.36\r\n3,0.42\r\n1,-0.10\r\n'
    new=raw.replace('3,0.42','3,0.58')
    cfg=tmp_path/'plan.json';ref=tmp_path/'guide.png'
    Image.new('RGB',(540,360),'#eef0f0').save(ref)
    panel={'id':'return','mark':'','kind':'line_symbol','box':[.05,.08,.90,.84],
           'axes':['Stage position (mm)','Sensor output (V)'],'colors':['#4A6C7E'],
           'ranges':{'x':[0,6,1],'y':[-.2,.8,.2]},'line_styles':['dash'],'workbook_layout':'source_columns',
           'table':{'csv':raw,'sha256':digest(raw.encode()),'provenance':'synthetic'}}
    cfg.write_text(json.dumps({'source':ref.name,'sha256':digest(ref.read_bytes()),'delivery_mode':'Native',
                               'visual_review':False,'require_split':False,'chart_figure':{'panels':[panel]}}))
    old=tmp_path/'orig.csv';rev=tmp_path/'rev.csv';old.write_bytes(raw.encode());rev.write_bytes(new.encode())
    issued=tmp_path/'issued'
    assert run_request('按参考图重建可编辑 PPT',sources=[ref,cfg],destination=issued)['status']=='succeeded'
    files=[rev,issued/'figure.pptx',old,issued/'reconstruction.json'];pins=[v.read_bytes() for v in files]
    req='用修订 CSV 只更新面板“return”中系列“Voltage (V)”的 Y 数据。';dst=tmp_path/'after'
    assert run_request(req,sources=files,destination=dst)['status']=='succeeded'
    assert [v.read_bytes() for v in files]==pins
    report=json.loads((dst/'reconstruction.json').read_bytes());receipt=report['chart_source_refresh']
    assert receipt['changed_points']==1 and receipt['changed_worksheet_rows_sample']==[4] and receipt['series_column']=='B'
    assert receipt['x_header']=='Stage, mm' and report['native_workbook_readback']['return']['series']==1
    assert receipt['saved_y_bounds']=={'min':'-0.2','max':'0.8'}
    before,after=parts(pins[1]),parts((dst/'figure.pptx').read_bytes())
    cp,bp,sp=receipt['chart_part'],receipt['workbook_part'],'ppt/slides/slide1.xml'
    assert changed(before,after)=={cp,bp,sp}
    ch=xml(before[cp]);series,=list(ch.iter(C+'ser'))
    yy=series.find(f"{C}yVal/{C}numRef/{C}numCache/{C}pt[@idx='2']/{C}v")
    assert Decimal(yy.text)==Decimal('0.42');yy.text='0.58'
    assert canonical(ch)==canonical(xml(after[cp]))
    w0,w1=parts(before[bp]),parts(after[bp]);assert changed(w0,w1)=={'xl/worksheets/sheet1.xml'}
    sheet=xml(w0['xl/worksheets/sheet1.xml']);v=sheet.find(f".//{W}c[@r='B4']/{W}v")
    assert Decimal(v.text)==Decimal('0.42');v.text='0.58'
    assert canonical(sheet)==canonical(xml(w1['xl/worksheets/sheet1.xml']))
    with BytesIO(after[bp]) as stream:
        wb=load_workbook(stream,read_only=True,data_only=False)
        assert list(wb.active.values)==[('Stage, mm','Voltage (V)'),(5,.15),(3,.36),(3,.58),(1,-.1)]
        wb.close()
    # A reported point is not permission to associate an arbitrary or stale chart/source.
    second=tmp_path/'next.csv';second.write_bytes(new.replace('1,-0.10','1,-0.08').encode())
    assert run_request(req,sources=[dst/'figure.pptx',dst/'reconstruction.json',old,second],destination=tmp_path/'stale')['status']=='needs_input'
    for tag,bad in [('x',new.replace('5,0.15','4,0.15')),('outside',new.replace('3,0.58','3,0.9'))]:
        wrong=tmp_path/(tag+'.csv');wrong.write_bytes(bad.encode())
        assert run_request(req,sources=[wrong,*files[1:]],destination=tmp_path/(tag+'-out'))['status']=='needs_input'


def test_one_series_uses_only_the_attested_two_column_layout():
    from chart_source_columns import validate
    p={'kind':'scatter','colors':['#000000'],'workbook_layout':'source_columns',
       'table':{'csv':'measure (s),response\r\n0,1\r\n1,2\r\n'}}
    validate(p)
    for defect in ({'workbook_layout':'series_blocks'},{'kind':'column'},{'xy_tables':[]},{'data_windows':{}},
                   {'colors':[]},{'table':{'csv':'x,A,B\n0,1,2\n'}},{'table':{'csv':'x,x\n0,1\n'}},
                   {'table':{'csv':'x,\n0,1\n'}},{'table':{'csv':'"unclosed,y\n0,1\n'}}):
        with pytest.raises(ValueError):validate({**p,**defect})


def test_unique_implicit_target_matches_explicit_cli_and_keeps_source_roles(tmp_path,capsys):
    # Two visible panels; the selected label occurs on only one.
    src=inputs(tmp_path,neighbor=OTHER.replace("Trace δ","Neighbor δ"))
    args=[x for f in src for x in ("--source",str(f))]
    outputs=[]
    for name,query in [("named",Q),("unnamed",Q.replace("面板“north”中","")),("english",EN.replace(' in panel "north"',''))]:
        dest=tmp_path/name
        main(["--request",query,*args,"--execute","--brief","--output",str(dest)])
        result=json.loads(capsys.readouterr().out);assert result["status"]=="succeeded"
        outputs.append((dest/"figure.pptx").read_bytes())
        receipt=json.loads((dest/"reconstruction.json").read_text())["chart_source_refresh"]
        assert (receipt["panel_id"],receipt["series_column"],receipt["changed_worksheet_rows_sample"])==("north","C",[3,5])
    assert outputs[0]==outputs[1]==outputs[2]
    q=Q.replace("面板“north”中","")
    for i,files in enumerate((src[:-1],src+[src[0]],src[:-1]+[src[2]])):
        dst=tmp_path/f"wrong-roles-{i}";r=run_request(q,sources=files,destination=dst)
        assert r["status"]=="needs_input" and not dst.exists()


def test_implicit_target_does_not_guess_between_matching_panels(tmp_path,capsys):
    src=inputs(tmp_path);q=Q.replace("面板“north”中","")
    def blocked(query,name):
        dest=tmp_path/name
        with pytest.raises(SystemExit) as exit_status:
            main(["--request",query,*[x for f in src for x in ("--source",str(f))],"--execute","--brief","--output",str(dest)])
        assert exit_status.value.code==2
        r=json.loads(capsys.readouterr().out);assert r["status"]=="needs_input" and not dest.exists()
        return json.dumps(r,ensure_ascii=False)
    # Only north matches the original CSV, but both charts have that label.
    assert "south, north" in blocked(q,"ambiguous")
    msg=blocked(q.replace("Trace δ","unknown voltage"),"absent")
    assert "south: Trace α" in msg and "north: Trace α" in msg
    # A sidecar-only claim that the neighbor lost its duplicate is insufficient.
    rep=json.loads(src[3].read_bytes());rep["panels"][0]["series"][1]="renamed";src[3].write_text(json.dumps(rep))
    assert "series inventories disagree" in blocked(q,"contradictory")
