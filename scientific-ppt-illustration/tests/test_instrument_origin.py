# SPDX-License-Identifier: MIT
"""All samples are invented. Source integration and projected values, not desktop acceptance."""
import json,sys
from hashlib import sha256
from pathlib import Path
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from scientific_ppt import main
from instrument_origin import inspect, build
from instrument_xy import read

Q="用 Origin 将这份原始数据绘制成 CV 极化曲线，输出原生 OPJU。"
COR="CorrW ASCII\nExpType=ID_CV\nAxisType=IVSE\nCurrent/µA,Potential/mV\n-3.25,-110\n2.75,42\n.32,-110\n-1.2,-150\n"
IDF="version=1\nmethod=Cyclic Voltammetry\npretreatment_data\n2\n2\n99 89\n88 77\nprimary_data\n3\n4\n-.31 -.0004 -.32\n.06 .0001 .055\n-.31 -.0006 -.296\n-.45 -.0007 -.433\n"
HASH=lambda x:sha256(x.read_bytes()).hexdigest()
def write(p,s):p.write_bytes(s.encode());return p
def config(raw,fields,x,y,tech="CV"):
    item={"id":"main","source":raw.name,"technique":tech,"curves":[{"x":x,"y":y}],"instrument_columns":{
        "sha256":HASH(raw),"columns":[{"role":r,"unit":u} for r,u in fields]}}
    cfg=raw.with_suffix(".json");cfg.write_text(json.dumps({"figures":[{"panels":[item]}]}));return cfg
def cli(capsys,query,paths,dest=None):
    args=["--brief","--request",query,*[a for p in paths for a in ("--source",str(p))]]
    if dest is None:main(args)
    else:
        with pytest.raises(SystemExit) as err:main([*args,"--execute","--output",str(dest)])
        assert err.value.code==2 and not dest.exists()
    return json.loads(capsys.readouterr().out)

def test_reordered_cor_and_measured_idf_go_through_original_curve_writer(tmp_path,capsys,monkeypatch):
    import workflow_actions
    from origin_native import table
    from polarization_voltage import resolve
    cor=write(tmp_path/"return.cor",COR);idf=write(tmp_path/"wave.idf",IDF)
    assert "primary_data lines 11–14" in cli(capsys,Q,[idf])["source_binding"]["input_issue"]
    fields=[("applied_potential","V"),("current","A"),("measured_potential","V")]
    cfg=config(idf,fields,2,1)
    cases=[(cor,[],[[-.110,-3.25],[.042,2.75],[-.110,.32],[-.150,-1.2]],[5,8],"source_headers",1),
           (cfg,[idf],[[-.32,-.0004],[.055,.0001],[-.296,-.0006],[-.433,-.0007]],[11,14],"user_reviewed_columns_bound_to_source_sha256",2)]
    for source,extra,expected,row_lines,basis,xi in cases:
        received=[]
        rec=inspect(source,extra,Q);raw=idf if extra else cor
        panel=cli(capsys,Q,[source,*extra])["source_binding"]["parameters"]
        instrument=panel["instrument"];assert instrument["data_lines"]==row_lines and instrument["rows"]==4
        assert instrument["source_sha256"]==HASH(raw) and instrument["selected_columns"]["x"]==xi
        assert panel["panels"][0]["first_curve"]["source_column_evidence"]==basis
        assert panel["panels"][0]["first_curve"]["source_reference"] is None
        if extra:assert instrument["excluded_pretreatment"]=={"lines":[6,7],"rows":2}
        def host(project,destination,*,polarization_binding):
            p=json.loads(project.read_text())["figures"][0]["panels"][0]
            src=project.parent/p["source"];resolve(p,src,{},polarization_binding["requested_voltage_unit"])
            _,v=table(src,p,_polar_prepared=True);received.append(v.tolist())
            destination.write_bytes(b"test-only host stub");return destination
        monkeypatch.setattr(workflow_actions,"_origin_build",host)
        target=tmp_path/(source.stem+".opju");build(source,extra,Q,target,rec)
        assert len(received)==1
        for changed,trusted in zip(received[0],expected,strict=True):assert changed==pytest.approx(trusted)
        r=cli(capsys,Q,[source,*extra],tmp_path/("unissued-"+source.stem+".opju"))
        assert r["status"]=="needs_input" and "allow_host" in str(r)
    raw=cfg.read_text();data=json.loads(raw);del data["figures"][0]["panels"][0]["curves"];cfg.write_text(json.dumps(data))
    with pytest.raises(ValueError,match="Applied and measured"):inspect(cfg,[idf],Q)

def test_known_time_method_uses_time_current_not_voltage_or_sweep(tmp_path,capsys):
    raw=write(tmp_path/"steps.idf","version=1\nmethod=Chronoamperometry\nprimary_data\n3\n3\n-.14 0 26\n-.27 300 26\n-.08 900 27\n")
    cfg=config(raw,[("current","mA"),("time","ms"),("applied_potential","mV")],1,0,tech="IT")
    q="用 Origin 绘制 IT 计时安培曲线，输出原生 OPJU。"
    b=inspect(cfg,[raw],q);assert b["panels"][0]["axes"]==["Time (ms)","Current (mA)"]
    assert b["instrument"]["selected_columns"]=={"x":1,"y":0}
    assert cli(capsys,q,[cfg,raw])["source_binding"]["parameters"]["instrument"]["technique"]=="IT"
    with pytest.raises(ValueError,match="method"):inspect(cfg,[raw],Q)
    raw.write_bytes(raw.read_bytes().replace(b".27",b".37"))
    with pytest.raises(ValueError,match="sha256"):inspect(cfg,[raw],q)

def test_controls_refuse_before_host_even_if_output_is_named(tmp_path,capsys):
    for i,(ext,txt,term) in enumerate([
        (".idf",IDF.replace("3\n4\n","3\n5\n"),"Truncated"),
        (".idf",IDF+"1 2 3\n","extra"),(".idf",IDF.replace("Cyclic Voltammetry","Unspecified"),"Unsupported declared"),
        (".idf",IDF.replace("Cyclic Voltammetry","Linear Sweep"),"disagrees"),(".idf",IDF.replace("Cyclic Voltammetry","Impedance"),"Unsupported declared"),
        (".cor",COR.replace("Current/µA","Current/MA"),"role/unit"),(".cor",COR.replace(".32,-110",".32,nan"),"numeric"),
        (".cor",COR+"0.3\n","width"),(".cor",COR.replace("Potential/mV","Potential"),"header"),
        (".cor",COR.replace("Current/µA,Potential/mV","Frequency/mHz,Zreal/Ohm").replace("ID_CV","ID_EIS"),"Unsupported declared"),
        (".cor","CSStudioFile,ID_CV,unknown\nX,Y\n1,2\n","signature"),
    ]):
        raw=write(tmp_path/(str(i)+ext),txt);r=cli(capsys,Q,[raw],tmp_path/(str(i)+".opju"))
        assert r["status"]=="needs_input" and term.casefold() in str(r).casefold()
        assert "allow_host" not in str(r),r

def test_recheck_source_before_publishing_and_preserve_human_destination(tmp_path,monkeypatch):
    import workflow_actions
    raw=write(tmp_path/"a.cor",COR);checked=inspect(raw,[],Q);dst=tmp_path/"a.opju"
    def change_source(project,out,**kw):
        out.write_bytes(b"host output");write(raw,COR.replace("-3.25","-3.26"))
    monkeypatch.setattr(workflow_actions,"_origin_build",change_source)
    with pytest.raises(ValueError,match="changed during native delivery"):build(raw,[],Q,dst,checked)
    assert not dst.exists()
    dst.write_bytes(b"existing");write(raw,COR)
    with pytest.raises(ValueError):build(raw,[],Q,dst,checked)
    assert dst.read_bytes()==b"existing"

def test_role_consent_preserves_selected_source_and_vetoes_before_host(tmp_path,capsys):
    raw=write(tmp_path/"q.idf",IDF)
    fields=[("applied_potential","V"),("current","A"),("measured_potential","V")]
    measured=config(raw,fields,2,1).rename(tmp_path/"measured.json")
    applied=config(raw,fields,0,1).rename(tmp_path/"applied.json")
    for recipe,query,need in (
        (measured,"使用实测电位，不要用设定电位作为横坐标。",2),
        (applied,"横轴采用程序电位；不要用实测电位。",0),
        (measured,"Use measured potential rather than programmed potential.",2),
        (applied,"用设定电位而不是实测电位。",0),
        (measured,"不要用“设定电位”作为横坐标。",2),
    ):
        block=cli(capsys,Q+query,[recipe,raw])["source_binding"]
        assert "input_issue" not in block and block["parameters"]["instrument"]["selected_columns"]["x"]==need
    for i,(recipe,query) in enumerate([
        (applied,"不要用设定电位作为横坐标。"),(measured,"不用实测电位。"),(applied,"使用实测电位，不要用设定电位。"),
        (measured,"用程序电位。"),(applied,"Do not use programmed potential as the x-axis."),
        (measured,"实测电位，不要用实测电位。"),(applied,"设定电位不允许作为横轴。"),(measured,"不用实测电位也不用程序电位。"),
    ]):
        r=cli(capsys,Q+query,[recipe,raw],tmp_path/f"excluded-{i}.opju")
        assert r["status"]=="needs_input" and "allow_host" not in str(r)
    generic=write(tmp_path/"generic.cor",COR)
    blocked=cli(capsys,Q+"不要用设定电位作为横坐标。",[generic],tmp_path/"unknown.opju")
    assert "allow_host" not in str(blocked) and "exclusion" in str(blocked)
    # A negative is not enough to invent a measured sensor; wrong or duplicate role maps remain invalid.
    dupe=config(raw,[("measured_potential","V"),("current","A"),("measured_potential","V")],2,1)
    r=cli(capsys,Q+"用实测电位。",[dupe,raw],tmp_path/"dup.opju");assert "Duplicate roles" in str(r) and "allow_host" not in str(r)

def test_unconsumed_x_choices_and_short_roles_do_not_change_a_reviewed_column(tmp_path,capsys):
    raw=write(tmp_path/"paired.idf",IDF)
    fields=[("applied_potential","V"),("current","A"),("measured_potential","V")]
    a=config(raw,fields,0,1).rename(tmp_path/"command.json");m=config(raw,fields,2,1).rename(tmp_path/"observed.json")
    for i,phrase in enumerate(("横坐标用实测，不用程序。","横坐标用实测电压，不用程序电压。","不用程序，横轴选实测。",
                               "横坐标选仪器实记的那一列。","选择第二原始通道作为 X 轴。","横轴用实测，不用默认输出。","横坐标按仪器实记项。","原始列选择次序不同的那一项。")):
        r=cli(capsys,Q+phrase,[a,raw],tmp_path/f"x-{i}.opju")
        assert r["status"]=="needs_input" and "allow_host" not in str(r)
        if i>=3:
            r=cli(capsys,Q+phrase,[m,raw],tmp_path/f"unknown-{i}.opju")
            assert "allow_host" not in str(r)  # even a plausibly correct mapping is not proven
        else:
            j=cli(capsys,Q+phrase,[m,raw])["source_binding"]
            assert "input_issue" not in j and j["parameters"]["instrument"]["selected_columns"]["x"]==2
    for phrase,unit in (("横轴用 V。","V"),("横坐标单位用 mV。","mV"),("横轴显示为 Measured potential (mV)。","mV"),
                        ("横轴不用 mV。","V"),("横坐标用 E (V)。","V"),("不要调整曲线颜色。","V")):
        b=cli(capsys,Q+phrase,[m,raw])["source_binding"]
        assert "input_issue" not in b and b["parameters"]["panels"][0]["axes"][0]==f"Measured potential ({unit})"

def test_instrument_requests_never_hide_a_data_transform(tmp_path,capsys,monkeypatch):
    import workflow_actions
    from scientific_ppt import run_request
    from instrument_origin import _project
    from tempfile import TemporaryDirectory
    monkeypatch.setattr(workflow_actions,"_origin_build",lambda *a,**k:pytest.fail("host reached"))
    cor=write(tmp_path/"signed.cor",COR);raw=write(tmp_path/"signed.idf",IDF)
    cfg=config(raw,[("applied_potential","V"),("current","A"),("measured_potential","V")],2,1)
    inputs={p:p.read_bytes() for p in (cor,raw,cfg)}
    for source,attachments in [(cor,[cor]),(cfg,[cfg,raw])]:
        for tail in ("把电流取反再画","Take the absolute value of current","按电位从小到大排序",
                     "Divide the current by electrode area","不要取反，但请排序数据行"):
            dest=tmp_path/"not-produced.opju";msg=cli(capsys,Q+tail,attachments,dest)
            assert "source-preserving" in str(msg["missing"]) and "allow_host" not in str(msg["missing"])
            assert run_request(Q+tail,sources=attachments,allow_host=True,destination=dest)["status"]=="needs_input"
        with TemporaryDirectory() as tmp:
            baseline=_project(source,attachments[1:],Q,Path(tmp))[0]
            for tail in ("不取反，保留原序","Do not negate the current","按原序绘制，图例按名称排序"):
                b=_project(source,attachments[1:],Q+tail,Path(tmp))[0]
                assert b["instrument"]==baseline["instrument"] and b["panels"]==baseline["panels"]
    assert all(p.read_bytes()==data for p,data in inputs.items())

def test_positive_ordinate_elections_require_a_source_quantity(tmp_path,capsys,monkeypatch):
    from scientific_ppt import run_request
    import workflow_actions
    monkeypatch.setattr(workflow_actions,"_origin_build",lambda *a,**k:pytest.fail("host reached"))
    raw=write(tmp_path/"raw.cor",COR);src=[raw];base=inspect(raw,[],Q)
    for i,(tail,reason) in enumerate([
        ("纵坐标用电流的累计和","source signed current"),("Plot the cumulative sum of current","source signed current"),
        ("用电流的某个设备计算指标","source signed current"),("Plot only the absolute current","source signed current"),("取电流的相反数作图","source signed current"),
        ("纵坐标按仪器计算的第一个量","source signed current"),("Plot a three-point median of the current","source signed current"),
        ("Use the offset-corrected current","source signed current"),("Use voltage as the Y axis","source signed current"),
        ("纵轴用 mA","source signed current"),("只反转电流轴刻度，保留原始电流","Axis display direction"),
        ("Reverse the current axis display direction","Axis display direction"),
    ]):
        dest=tmp_path/f"unknown-{i}.opju";j=cli(capsys,Q+tail,src,dest)
        assert reason in str(j["missing"]) and "allow_host" not in str(j["missing"]),tail
        assert run_request(Q+tail,sources=src,destination=dest,allow_host=True)["status"]=="needs_input"
    for tail in ("纵坐标用原始有符号电流","Y axis: Current (µA)","纵轴用 Current/µA","纵轴用 µA",
                 "Plot the raw signed current vs potential","Do not compute the cumulative sum of current",
                 "不要用电流的累计和，只画实测电流","不要反转电流坐标轴的显示方向","Do not reverse the current axis display direction",
                 "保留纵轴原有刻度","不改变图例颜色","横轴用 V。"):
        b=inspect(raw,[],Q+tail)
        assert base["instrument"]==b["instrument"] and b["panels"]==base["panels"],tail
    for q in ("Do not plot the cumulative sum of current","不要画电流的累计和"):
        with pytest.raises(ValueError):inspect(raw,[],q)
    assert raw.read_text()==COR

def test_raw_curve_noun_does_not_authorize_a_changed_ordinate(tmp_path,capsys):
    # Keep the complete scientific carrier sentence: substitutions appended to the
    # very same sentence must fail for their own reason, not because the base failed.
    p=write(tmp_path/"scan.cor",COR);src=[p]
    base="用 Origin 绘制这份 CV 的电位-电流曲线"
    for query in (base+"，交付原生 OPJU。",base+"并保留原始电流，交付原生 OPJU。",
                  "用 Origin 绘制 CV 的 I–E 曲线，输出原生 OPJU。",base+"。不要把电流换成相反数。",
                  base+"。不要取反，保留原序。",base+"。把电流设为原始有符号电流。"):
        b=cli(capsys,query,src)["source_binding"]
        assert b["parameters"]["instrument"]["selected_columns"]=={"x":1,"y":0} and "input_issue" not in b
    for i,suffix in enumerate(("。把电流换成相反数","。把电流映为仪器剩余量","。电流赋值为设备的第三列","并把电流换成相反数","并换成仪器修订后的幅度",
                              "。将电流替换为未知函数输出","。Change the current to its opposite",
                              "。Replace signed current with cumulative current","的派生累计和")):
        r=cli(capsys,base+suffix+"。",src,tmp_path/f"replaced-{i}.opju")
        assert "source signed current" in str(r["missing"]) and "allow_host" not in str(r["missing"])
