# SPDX-License-Identifier: MIT
"""Saved-group width: true archived source for CLI scope; an explicit test adapter for host behavior."""
from contextlib import contextmanager
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
import json
import os
import re
import sys

import pytest
PKG=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(PKG/"scripts"))
import origin_group_width as width
from origin_projects import receipt
from scientific_ppt import plan_request,run_request
from test_origin_changes import Graph,Layer,Plot

Q="把已保存的 Origin 工程中这组曲线的线宽统一改为 2 pt，保留原始数据和图例"
Q2="将已有的 Origin 工程中这组曲线的线宽统一改为 0.75 pt，保持其余系列不变"
OPJU=PKG.parent/"docs/gallery/output/xas/projects/panel_xanes.opju"
NAMES=["Panel_B","Panel_C","Panel_D"]
def selector(points=2, pin=None, *, graph="Spectra", layer=0, index=1):
    cfg=dict(graph=graph,layer=layer,groups=[dict(index=index,datasets=NAMES[:],members=[{"line_pt":points} for _ in NAMES])])
    return cfg | ({"source_sha256":pin} if pin else {})


@pytest.mark.parametrize("q,spec",[
    (Q,{"graph":"Spectra","x":{"range":[8950,9000]}}),(Q2,selector()),
    (Q,selector()|{"legend":[20,30]}),(Q,selector()|{"source_sha256":"0"*64}),
    (Q,{"graph":"Spectra","plots":[{"index":0,"dataset":"Panel_B","line_pt":2}]}),
    (Q,selector()|{"groups":[{**selector()["groups"][0],"members":[{},{"line_pt":2},{"line_pt":2}]}]}),
    (Q.replace("2 pt","2"),selector()),(Q.replace("2 pt","2 mm"),selector()),(Q.replace("2 pt","0 pt"),selector()),
    (Q.replace("2 pt","2 至 3 pt"),selector()),(Q.replace("线宽统一","线宽，统一"),selector()),
    (Q.replace("这组曲线","两个曲线组"),selector()),(Q+"，同时把横轴改为 0 至 5",selector()),
    (Q+"，并嵌入 PPT 图页",selector()),(Q+"并保持另一组线宽不变",selector()),
])
def test_real_saved_project_does_not_dispatch_mismatched_or_partial_edit(tmp_path,monkeypatch,q,spec):
    side=tmp_path/"patch.json";side.write_text(json.dumps(spec));out=tmp_path/"candidate.opju"
    pins=[f.read_bytes() for f in (OPJU,side)]
    def no(*a,**kw):pytest.fail("host must not start")
    monkeypatch.setattr("origin_session.origin_session",no)
    monkeypatch.setattr("origin_projects.edit",no)
    plan=plan_request(q,sources=[OPJU,side]);binding=plan["source_binding"]
    assert binding["mode"]=="origin_saved_group_width" and binding["state"]=="invalid_supplied_input"
    assert run_request(q,sources=[OPJU,side],destination=out,allow_host=True)["status"]=="needs_input"
    assert [f.read_bytes() for f in (OPJU,side)]==pins and not out.exists() and not receipt(out).exists()


def test_discovery_and_linux_permission_boundary(tmp_path,monkeypatch):
    out=tmp_path/"new.opju"
    pin=sha256(OPJU.read_bytes()).hexdigest()
    side=tmp_path/"sel.json";side.write_text(json.dumps(selector(.75,pin)))
    b=plan_request(Q2,sources=[OPJU,side])["source_binding"]
    assert b["parameters"]["line_pt"]==.75 and b["source_sha256"]==pin and b["missing_inputs"]==["allow_host"]
    assert b["parameters"]["selection"]=={"graph":"Spectra","layer":0,"index":1,"datasets":NAMES}
    assert "PPT/OLE" in b["delivery_boundary"]
    assert run_request(Q2,sources=[OPJU,side],destination=out)["status"]=="needs_input"
    monkeypatch.setattr(width,"_PLATFORM","linux")
    st=run_request(Q2,sources=[OPJU,side],destination=out,allow_host=True)
    assert st["status"]=="failed" and "Windows OriginPro" in str(st["nodes"]) and not out.exists()


def test_no_source_unified_brief_agrees_with_real_width_gate(tmp_path):
    import subprocess
    prompt="把已有的 OPJU 工程中的整组曲线的线宽统一设为 1.75 pt，保持原始数据和原生图例不变"
    def cli(q,*more):
        r=subprocess.run([sys.executable,str(PKG/"scripts"/"scientific_ppt.py"),"--brief","--request",q,*more],
                         cwd=tmp_path,capture_output=True)
        return json.loads(r.stdout)
    plan=cli(prompt)
    assert plan["route"]=="origin_curve_style" and plan["parameters"]["line_pt"]==1.75
    assert set(plan["missing_inputs"])=={"source","allow_host"} and "patch" not in str(plan["required_inputs"]).lower()
    assert plan["source_binding"]["run_output"]=="--output <new .opju>"
    denied=cli(prompt,"--execute","--output",str(tmp_path/"out.opju"))
    assert denied["status"]=="needs_input" and set(next(iter(denied["missing"].values())))==set(plan["missing_inputs"])
    invalid=cli(prompt.replace("1.75 pt","thick"));assert "Specify one existing" in str(invalid["missing_inputs"])
    control=cli("修改已有 Origin 工程的横轴范围")
    assert "origin_saved_group_width" not in str(control)
    assert not list(tmp_path.iterdir())


def test_palette_and_axis_context_remain_nonwidth_actions():
    assert width.requested("把这份 Origin 工程中这组曲线的配色改为 #AA11AA、#003355，保持线宽不变") is None
    assert width.requested("只调整 Origin 工程中曲线的坐标范围；这组曲线当前的线宽为 2 pt") is None


# This synthetic format is NOT an Origin document; it explicitly serializes the
# test state at save, then creates fresh proxies on reopen. Do not use outside tests.
def pack(state):return b"CPYUA\n"+json.dumps(state,sort_keys=True).encode()
def unpack(buf):return json.loads(buf.split(b"\n",1)[1])
def initial(multi=False,linked=False):
    def plot(name,g=0,j=0):return dict(name=name,group=g,pt=1+j/10,rgb=128+j,x="Sheet_A",y=name,rows="0:2:0:2")
    def lay(plots,link=0):return dict(plots=plots,legend="\\l(1) %(1)\n\\l(2) %(2)",link=link,xlim=[0,2,1],
                                      palette=[0x234567,0x783412,0x890088])
    return dict(graphs={"Spectra":[lay([plot("ref"),*(plot(n,1 if i==0 else 2,i+1) for i,n in enumerate(NAMES)),plot("tail",0,4)],1 if linked else 0),
                                  lay([plot("otherlayer")])],
                        "Peer":[lay([plot("peer-first",1),plot("peer-second",2)] if multi else [plot("peer")])]},
                cells=[0.125,17.25,3],formula="A*2")


class Host:
    """Adapter only for the native session API; production inventory/edit/guards still execute."""
    def __init__(self,mutate=None):self.vars={};self.mutate=mutate;self.saves=0
    def new(self):self.g=[];self.active=None
    def open(self,path):
        self.state=unpack(Path(path).read_bytes());self.g=[]
        for name,layers in self.state["graphs"].items():
            viewed=[]
            for x in layers:
                ps=[]
                for j,raw in enumerate(x["plots"]):
                    p=Plot(raw["name"],raw["group"]);p.fields.update({"line.width":raw["pt"],"color":raw["rgb"]})
                    p.colorinc=1;p.source=raw;ps.append(p)
                l=Layer(*ps,parent=x["link"]);l.data=x;l.xlim=tuple(x["xlim"])
                l.fields.update({f"plot{j+1}.pid":p.source.get("pid",200) for j,p in enumerate(ps)})
                l.activate=lambda l=l:setattr(self,"active",l)
                l.obj.GraphObjects=[SimpleNamespace(Name="Legend",Text=x["legend"],GetNumProp=lambda k:0)]
                viewed.append(l)
            self.g.append(Graph(name,*viewed))
        return True
    def graph_list(self,role):return self.g
    def lt_exec(self,cmd):pass
    def get_lt_str(self,k):return self.vars.get(k,"")
    def set_lt_str(self,k,v):self.vars[k]=v
    def lt_float(self,k):
        if k.startswith("run.LoadOC"):return 0
        if k.startswith("spi_saved_lens_plot"):
            j=int(re.match(r"spi_saved_lens_plot\((\d+)",k)[1]);p=self.active.items[j].source
            self.vars.update(spiLensPlotX=p["x"],spiLensPlotY=p["y"],spiLensPlotRows=p["rows"],spiLensPlotUnit="s",spiLensPlotLabel="Time")
            return 1
        if k.startswith("spi_peer_group_color"):
            _,n,i=map(int,re.findall(r"\d+",k));return self.active.data["palette"][i]
        return 1
    def pages(self,role):
        if role!="w":return []
        class Book(list):name="Panel"
        def param(i):return SimpleNamespace(GetStrProp=lambda k:self.state["formula"])
        sheet=SimpleNamespace(name="Sheet",cols=1,rows=3,obj=[param(0)],get_labels=lambda k:["Author label"],to_list=lambda i:self.state["cells"])
        return [Book([sheet])]
    def save(self,path):
        for g in self.g:
            for l in g:
                for p in l.items:p.source["pt"]=p.get_float("line.width")
        if self.mutate:self.mutate(self.state)
        self.saves+=1;Path(path).write_bytes(pack(self.state));return True


def with_host(monkeypatch,mutate=None):
    host=Host(mutate)
    @contextmanager
    def fake():yield host
    monkeypatch.setattr("origin_session.origin_session",fake);monkeypatch.setattr(width,"_PLATFORM","win32")
    return host


@pytest.mark.parametrize("points,pinned,multi,layer",[(2,False,False,0),(.75,True,True,0),(.75,True,True,1)])
def test_actual_dispatcher_edits_only_preexisting_group_under_simulated_save_and_reload(tmp_path,monkeypatch,points,pinned,multi,layer):
    host=with_host(monkeypatch);before=initial(multi)
    if layer:before["graphs"]["Spectra"].reverse()
    src=tmp_path/"simulated.opju";src.write_bytes(pack(before));original=src.read_bytes();out=tmp_path/"simulated-edited.opju"
    files=[src]
    if pinned:
        spec=tmp_path/"selection.json";spec.write_text(json.dumps(selector(points,sha256(original).hexdigest(),layer=layer)));files.append(spec)
    st=run_request(Q if points==2 else Q2,sources=files,destination=out,allow_host=True)
    assert st["status"]=="succeeded",st["nodes"]
    target=deepcopy(before)
    for p in target["graphs"]["Spectra"][layer]["plots"][1:4]:p["pt"]=points
    assert host.saves==1 and unpack(out.read_bytes())==target and src.read_bytes()==original
    audit=json.loads(receipt(out).read_text())
    assert audit["verified_layers"]=={"Spectra":[layer]}
    assert audit["native_group_width"] | {"verification":None} == {
        "graph":"Spectra","layer":layer,"index":1,"datasets":NAMES,"line_pt":points,"verification":None}


@pytest.mark.parametrize("drift",["native-x","rows","palette","other-width","other-limits","legend","cells","formula","group","lost-width"])
def test_bad_native_save_refuses_to_publish_even_with_matching_target_widths(tmp_path,monkeypatch,drift):
    def mutate(d):
        layer=d["graphs"]["Spectra"][0];ps=layer["plots"]
        if drift=="native-x":ps[1]["x"]="Other_A"
        elif drift=="rows":ps[4]["rows"]="0:1:0:1"
        elif drift=="palette":layer["palette"][2]=12
        elif drift=="other-width":ps[0]["pt"]=2
        elif drift=="other-limits":d["graphs"]["Peer"][0]["xlim"][1]=8
        elif drift=="legend":layer["legend"]="static text"
        elif drift=="cells":d["cells"][1]=999
        elif drift=="formula":d["formula"]="A*100"
        elif drift=="group":ps[2]["group"]=0
        else:ps[2]["pt"]=1.25
    with_host(monkeypatch,mutate)
    src=tmp_path/"simulated.opju";orig=pack(initial());src.write_bytes(orig);out=tmp_path/"no.opju"
    s=run_request(Q,sources=[src],destination=out,allow_host=True)
    assert s["status"]=="failed" and not out.exists() and not receipt(out).exists() and src.read_bytes()==orig


@pytest.mark.parametrize("case",["multi","unpinned-multi","ungrouped","linked","wrong-index","wrong-order","not-line","alias-not-y"])
def test_only_unique_native_membership_and_plot_identity_authorize_edits(tmp_path,monkeypatch,case):
    h=with_host(monkeypatch);src=tmp_path/"simulated.opju";out=tmp_path/"no.opju"
    state=initial(multi=case in {"multi","unpinned-multi"},linked=case=="linked")
    if case=="ungrouped":
        for p in state["graphs"]["Spectra"][0]["plots"]:p["group"]=0
    if case=="alias-not-y":state["graphs"]["Spectra"][0]["plots"][1]["y"]="Other_B"
    if case=="not-line":state["graphs"]["Spectra"][0]["plots"][1]["pid"]=201
    orig=pack(state);src.write_bytes(orig);files=[src]
    if case in {"wrong-index","wrong-order","unpinned-multi"}:
        spec=selector(pin=sha256(orig).hexdigest() if case!="unpinned-multi" else None,index=0 if case=="wrong-index" else 1)
        if case=="wrong-order":spec["groups"][0]["datasets"].reverse()
        side=tmp_path/"sel.json";side.write_text(json.dumps(spec));files.append(side)
    st=run_request(Q,sources=files,destination=out,allow_host=True)
    assert st["status"]=="failed" and not h.saves and not out.exists() and src.read_bytes()==orig


def test_frozen_selector_and_target_cannot_change_between_binding_and_native_edit(tmp_path,monkeypatch):
    from origin_package import digest
    side=tmp_path/"same.json";src=OPJU;out=tmp_path/"new.opju"
    side.write_text(json.dumps(selector()));pin=digest(src.read_bytes())
    frozen={src:pin,side:digest(side.read_bytes())}
    bind=width.bind(width.requested(Q),src,side,pin)
    with pytest.raises(ValueError,match="differs"):
        width.execute(Q,src,side,out,frozen,bind|{"line_pt":1.0})
    out.write_bytes(b"original destination")
    with pytest.raises(ValueError,match="new OPJU"):
        width.execute(Q,src,side,out,frozen,bind)
    side.write_text(json.dumps(selector(.75)))
    with pytest.raises(ValueError,match="Frozen"):
        width.execute(Q,src,side,out,frozen,bind)
    assert out.read_bytes()==b"original destination" and not receipt(out).exists()


def test_racing_destination_is_not_overwritten_and_leaves_no_partial_journal(tmp_path,monkeypatch):
    with_host(monkeypatch)
    src=tmp_path/"simulated.opju";original=pack(initial());src.write_bytes(original);out=tmp_path/"race.opju"
    real_link=os.link
    def intercept(source,dest,*args,**kwargs):
        if Path(dest)==out:out.write_bytes(b"concurrent author output")
        return real_link(source,dest,*args,**kwargs)
    monkeypatch.setattr(os,"link",intercept)
    st=run_request(Q,sources=[src],destination=out,allow_host=True)
    assert st["status"]=="failed" and out.read_bytes()==b"concurrent author output"
    assert not receipt(out).exists() and src.read_bytes()==original


@pytest.mark.parametrize("points", [2.,.75])
@pytest.mark.skipif(sys.platform!="win32" or os.environ.get("SPI_TEST_PRIVATE_ORIGIN")!="1",
                    reason="requires explicitly authorized private Windows OriginPro")
def test_private_origin_reopens_existing_group_at_requested_width_without_regrouping(tmp_path,points):
    import numpy as np
    from origin_native import prepare,reopen,verify_table,table
    from origin_series import native_line_group
    from origin_session import origin_session
    csv=PKG.parent/"docs/gallery/xas-study/xanes.csv"
    src=tmp_path/"source.opju";out=tmp_path/"edited.opju"
    item=dict(id="spectra",kind="line",axes=["Photon energy (eV)","Normalized absorption"],legend="auto",group_curves="require")
    with origin_session() as op:
        original,_=prepare(op,item,csv,src,{"colors":["#0072B2","#D55E00","#009E73"]},{},native_only=True)
        name=original.name;old_text=original[0].label("Legend").text
    pin=sha256(src.read_bytes()).hexdigest()
    state=run_request(Q if points==2 else Q2,sources=[src],destination=out,allow_host=True)
    assert state["status"]=="succeeded",state["nodes"]
    with origin_session() as op:
        graph=reopen(op,out,name)
        assert [p.group for p in graph[0].plot_list()]==[1,2,2]
        assert [p.get_float("line.width") for p in graph[0].plot_list()]==pytest.approx([points]*3,abs=1e-6)
        native_line_group(op,graph,item["native_line_group"],verify=True)
        assert graph[0].label("Legend").text==old_text
        np.testing.assert_array_equal(verify_table(op,csv,item,return_values=True),table(csv,{})[1])
    assert sha256(src.read_bytes()).hexdigest()==pin
