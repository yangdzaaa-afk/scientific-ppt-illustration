# SPDX-License-Identifier: MIT
"""Actual native chart + independent shared key scoped edit, including every untouched part."""
from hashlib import sha256
import json,sys
from pathlib import Path
from zipfile import ZipFile
from lxml import etree as E
import pytest
from pptx import Presentation
from pptx.enum.dml import MSO_LINE_DASH_STYLE as Dash

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from scientific_ppt import plan_request,run_request
from reference_reconstruction import build
from shared_chart_series_edit import requested
from test_reference_chart_figure import fixture

C="http://schemas.openxmlformats.org/drawingml/2006/chart"
A="http://schemas.openxmlformats.org/drawingml/2006/main"
P="http://schemas.openxmlformats.org/presentationml/2006/main"
N={"a":A,"c":C,"p":P}

def assert_scoped(before,after,names,target,kinds,field,new):
    """Synthesize the only allowed XML leaf changes on the OLD package. Match exact new trees."""
    q=names.index(target)+1
    def expect(node,k,slot=None):
        if field=="line_style":
            path="p:spPr/a:ln" if slot else "c:spPr/a:ln"
            line,=node.xpath(path,namespaces=N)
            d=line.find("{"+A+"}prstDash")
            if d is None:d=E.SubElement(line,"{"+A+"}prstDash")
            d.set("val",new)
        else:
            if slot:
                paths=["p:spPr/"+("a:ln/" if (k in ("line","line_symbol") and slot=="sample") else "")+"a:solidFill/a:srgbClr"]
            elif k=="column":paths=["c:spPr/a:solidFill/a:srgbClr"]
            else:
                paths=["c:spPr/a:ln/a:solidFill/a:srgbClr"] if k!="scatter" else []
                if k!="line":paths+=["c:marker/c:spPr/"+p+"a:solidFill/a:srgbClr" for p in ("","a:ln/")]
            for path in paths:
                color,=node.xpath(path,namespaces=N);color.set("val",new)
    with ZipFile(before) as a,ZipFile(after) as b:
        assert a.namelist()==b.namelist()
        changed={p for p in a.namelist() if a.read(p)!=b.read(p)}
        assert changed=={"ppt/slides/slide1.xml",*(f"ppt/charts/chart{i}.xml" for i in range(1,len(kinds)+1))}
        for i,k in enumerate(kinds,1):
            part=f"ppt/charts/chart{i}.xml";root=E.fromstring(a.read(part));out=E.fromstring(b.read(part))
            series=root.xpath(".//c:ser",namespaces=N)
            assert [s.xpath("string(c:tx/c:strRef/c:strCache/c:pt/c:v)",namespaces=N) for s in series]==names
            expect(series[q-1],k)
            assert E.tostring(root,method="c14n")==E.tostring(out,method="c14n")
        part="ppt/slides/slide1.xml";root=E.fromstring(a.read(part));out=E.fromstring(b.read(part))
        k=kinds[0] if len(set(kinds))==1 else "color_only"
        for suffix in (["sample","sample marker"] if field=="rgb" and k=="line_symbol" else ["sample"]):
            sh,=root.xpath(".//p:sp[p:nvSpPr/p:cNvPr[@name=$name]]",name=f"legend {q} {suffix}",namespaces=N)
            expect(sh,k,suffix)
        assert E.tostring(root,method="c14n")==E.tostring(out,method="c14n")


def make(tmp_path,kinds,shared=True):
    ref,cfg,spec=fixture(tmp_path)
    for k,p in zip(kinds,spec["chart_figure"]["panels"],strict=True):p["kind"]=k
    if all(k in ("line","line_symbol") for k in kinds):
        for p in spec["chart_figure"]["panels"]:p.update(line_styles=["solid","dash"],colors=["#222222"]*2)
    if not shared:del spec["chart_figure"]["shared_legend"]
    cfg.write_text(json.dumps(spec));out=tmp_path/"first";build(cfg,out)
    return [out/"figure.pptx",out/"reconstruction.json"]

@pytest.mark.parametrize("kinds,field,new,token",[
    (["line"]*2,"line_style","dashDot","线型改为点划线"),(["line_symbol"]*2,"rgb","783477","颜色改为#783477"),
    (["scatter"]*2,"rgb","783477","颜色改为#783477"),(["column","line"],"rgb","783477","颜色改为#783477")])
def test_exact_group_preserving_native_xml_and_all_other_parts(tmp_path,kinds,field,new,token):
    sources=make(tmp_path,kinds);original=[f.read_bytes() for f in sources]
    query=f"请把所有面板和共享图例中系列“Amber”的{token}。"
    advisory=plan_request(query,sources=sources)
    assert advisory["source_binding"]["mode"]=="shared_chart_series_edit"
    out=tmp_path/"second";state=run_request(query,sources=sources[::-1],destination=out)
    assert state["status"]=="succeeded"
    assert_scoped(sources[0],out/"figure.pptx",["Blue","Amber"],"Amber",kinds,field,new)
    assert [f.read_bytes() for f in sources]==original
    rep=json.loads((out/"reconstruction.json").read_bytes())
    assert rep["shared_series_edit"]["target_panels"]==2 and rep["figure_sha256"]==sha256((out/"figure.pptx").read_bytes()).hexdigest()
    assert rep["powerpoint_validation"]=="not_run" and rep["visual_validation"]=="not_run"
    if kinds==["line","line"]:
        next_pair=[out/"figure.pptx",out/"reconstruction.json"];third=tmp_path/"third"
        assert run_request("将全部面板及共用图例中的系列“Blue”的颜色设为#345678。",sources=next_pair,destination=third)["status"]=="succeeded"
        assert_scoped(next_pair[0],third/"figure.pptx",["Blue","Amber"],"Blue",kinds,"rgb","345678")


@pytest.mark.parametrize("case",["no_group","unknown","single_panel","extra_action","stale","manual_drift","color_collision","mixed_dash","name_collision","wrong_key","wrong_report","extra_file","manual_operations","host"])
def test_never_match_unrelated_names_or_partially_recolor(tmp_path,case):
    kinds=["line"]*2 if case not in ("color_collision","mixed_dash") else ["line","column"]
    src=make(tmp_path,kinds,case!="no_group");doc,side=src
    query='把所有面板和共享图例中系列“Blue”的颜色改为#889944'
    if case=="unknown":query=query.replace("Blue","Missing")
    if case=="single_panel":query=query.replace("所有面板","左侧面板")
    if case=="extra_action":query+="，并把所有波峰调高"
    if case=="color_collision":query=query.replace("#889944","#B36229")
    if case=="mixed_dash":query=query.replace("颜色改为#889944","线型改为虚线")
    if case in ("stale","manual_drift","wrong_key"):
        deck=Presentation(doc)
        if case=="wrong_key":next(s for s in deck.slides[0].shapes if s.name=="legend 2 label").text="Blue"
        else:next(s for s in deck.slides[0].shapes if s.has_chart).chart.series[1].format.line.dash_style=Dash.ROUND_DOT
        deck.save(doc)
        if case!="stale":
            report=json.loads(side.read_bytes());report["figure_sha256"]=sha256(doc.read_bytes()).hexdigest()
            side.write_text(json.dumps(report))  # hash patch alone cannot make contradictory native semantics valid
    if case in ("name_collision","wrong_report"):
        report=json.loads(side.read_bytes())
        if case=="name_collision":report["panels"][0]["series"]=["Blue","Blue"]
        else:report["panels"][0]["table_sha256"]="a"*64
        side.write_text(json.dumps(report))
    if case=="extra_file":src.append(tmp_path/"reviewed.json")
    opts=({"operations":[{"slide":1,"shape_id":2,"move_mm":[1,2]}]} if case=="manual_operations" else {"allow_host":True} if case=="host" else {})
    original=[f.read_bytes() for f in src];out=tmp_path/"forbidden"
    state=run_request(query,sources=src,destination=out,**opts)
    assert state["status"]!="succeeded" and not out.exists() and [f.read_bytes() for f in src]==original


def test_does_not_capture_origin_or_pure_read_only_requests():
    assert requested("核对所有面板和共享图例中系列“Blue”的颜色。") is None
    assert requested("在Origin中把所有面板和共享图例中系列“Blue”的颜色改为#889944。") is None
    assert requested("把所有面板和共享图例中系列“Origin reference”的颜色改为#889944。")["series"]=="Origin reference"

def test_stale_workbook_name_blocks_even_if_report_sha_is_replaced(tmp_path):
    from io import BytesIO
    from openpyxl import load_workbook
    src=make(tmp_path,["line","line"]);doc,side=src;changed=tmp_path/"different.pptx"
    with ZipFile(doc) as a,ZipFile(changed,"w") as z:
        for info in a.infolist():
            data=a.read(info.filename)
            if info.filename=="ppt/embeddings/Microsoft_Excel_Sheet1.xlsx":
                book=load_workbook(BytesIO(data));book.active["B6"]="Different meaning"
                out=BytesIO();book.save(out);book.close();data=out.getvalue()
            z.writestr(info,data)
    report=json.loads(side.read_bytes());report["figure_sha256"]=sha256(changed.read_bytes()).hexdigest();side.write_text(json.dumps(report))
    out=tmp_path/"forbidden"
    state=run_request("请把所有面板和共享图例中系列“Amber”的颜色改为#112233。",sources=[changed,side],destination=out)
    assert state["status"]=="needs_input" and not out.exists()


def test_missing_receipt_noop_and_existing_directory_do_not_write(tmp_path):
    src=make(tmp_path,["line","line"]);out=tmp_path/"output"
    q="把所有面板和共享图例中系列“Blue”的颜色改为#113355"
    assert run_request(q,sources=src[:1],destination=out)["status"]=="needs_input" and not out.exists()
    assert run_request(q.replace("#113355","#222222"),sources=src,destination=out)["status"]=="needs_input" and not out.exists()
    out.mkdir();marker=out/"existing.txt";marker.write_text("keep this")
    state=run_request(q,sources=src,destination=out)
    assert state["status"]!="succeeded" and list(out.iterdir())==[marker] and marker.read_text()=="keep this"


def issued_names(tmp_path,names):
    # A legacy issued chart is the input, not a manufactured Office rewrite.
    _,cfg,spec=fixture(tmp_path)
    for p in spec['chart_figure']['panels']:
        raw=p['table']['csv'].replace('Blue,Amber',','.join(names))
        p['table'].update(csv=raw,sha256=sha256(raw.encode()).hexdigest())
    cfg.write_text(json.dumps(spec));out=tmp_path/'issued';build(cfg,out)
    return [out/'figure.pptx',out/'reconstruction.json']


@pytest.mark.parametrize('names,alias',[
    (['Fe^{2+}','Fe^{3+}'],'Fe³⁺'),
    (['TiO₂','TiO₂₋ₓ'],'TiO2−x'),
    (['T_{ref}','Tref'],'T_REF'), # subscript letters must remain distinct from a baseline word
])
def test_exact_source_and_formatted_native_shared_label(tmp_path,names,alias):
    src=issued_names(tmp_path,names)
    def q(name):return f'请把所有面板和共享图例中系列“{name}”的颜色改为#783477。'
    out=tmp_path/'edit';assert run_request(q(names[1]),sources=src,destination=out)['status']=='succeeded'
    assert_scoped(src[0],out/'figure.pptx',names,names[1],['line','column'],'rgb','783477')
    denied=tmp_path/'wrong'
    assert run_request(q(alias),sources=src,destination=denied)['status']=='needs_input' and not denied.exists()


@pytest.mark.parametrize('names',[['Fe^{3+}','Fe³⁺'],['TiO₂₋ₓ','TiO₂_{−x}']])
def test_different_workbook_names_same_native_shared_label_blocked(tmp_path,names):
    src=issued_names(tmp_path,names);out=tmp_path/'edit'
    q=f'请把所有面板和共享图例中系列“{names[0]}”的颜色改为#783477。'
    assert run_request(q,sources=src,destination=out)['status']=='needs_input' and not out.exists()


def test_shared_key_requires_real_subscript_not_same_plain_letters(tmp_path):
    from shared_chart_series_edit import _issued_label_key,_label_key
    from native_scripts import A
    p=E.Element(A+'p');r=E.SubElement(p,A+'r');E.SubElement(r,A+'t').text='T'
    r=E.SubElement(p,A+'r');style=E.SubElement(r,A+'rPr',baseline='-25000');E.SubElement(r,A+'t').text='ref'
    assert _label_key(p)==_issued_label_key('T_{ref}')
    style.set('baseline','0')
    assert _label_key(p)!=_issued_label_key('T_{ref}')
    assert _label_key(p)==_issued_label_key('Tref')


def test_saved_shared_line_also_in_key_natural_two_turns_and_protections(tmp_path):
    pair=make(tmp_path,["line","line"])
    q="给同事的另存版：请把全部面板里“Amber”的曲线改成点线，共用图例中的对应线段也同步修改。别改“Blue”、数据和单位。"
    out=tmp_path/"new";assert run_request(q,sources=pair,destination=out)["status"]=="succeeded"
    assert_scoped(pair[0],out/"figure.pptx",["Blue","Amber"],"Amber",["line","line"],"line_style","sysDot")
    fresh=[out/"figure.pptx",out/"reconstruction.json"];nextout=tmp_path/"next"
    assert run_request("第二轮只换颜色：请把所有面板和共享图例中系列“Amber”的颜色改为#228899。",sources=fresh,destination=nextout)["status"]=="succeeded"
    assert_scoped(fresh[0],nextout/"figure.pptx",["Blue","Amber"],"Amber",["line","line"],"rgb","228899")
    for wrong in [q.replace("全部面板","第一面板"),q.replace("别改“Blue”","别改“Amber”"),
                  q.replace("和单位","和把峰值翻倍"),q+" 把图一删掉",q.replace("也同步修改","不要改")]:
        assert run_request(wrong,sources=pair,destination=tmp_path/"forbidden")["status"]!="succeeded"
        assert not (tmp_path/"forbidden").exists()



def test_preservation_list_treats_quoted_series_as_one_exact_token(tmp_path):
    names=["铜和银、钾及钠","Amber"]
    pair=issued_names(tmp_path,names);original=[f.read_bytes() for f in pair]
    base='把所有面板和共享图例中系列“Amber”的颜色改为#765481。别改'
    out=tmp_path/"new"
    assert run_request(base+'“铜和银、钾及钠”、数据和单位。',sources=pair,destination=out)["status"]=="succeeded"
    assert_scoped(pair[0],out/"figure.pptx",names,"Amber",["line","column"],"rgb","765481")
    assert requested(base+'"铜和银、钾及钠"及单位。')=={"series":"Amber","rgb":"765481"}
    for clause in ['“Amber”及数据。','“铜和银、钾及钠”、数据和把峰高翻倍。',
                   '“铜和银、钾及钠、数据。','“铜和银、钾及钠"、数据。',
                   '数据、、单位。','数据及。','数据单位。']:
        assert "issue" in requested(base+clause)
    assert [f.read_bytes() for f in pair]==original
