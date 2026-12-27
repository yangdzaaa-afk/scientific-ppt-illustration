# SPDX-License-Identifier: MIT
"""Saved project routing guards; real archived inputs, no simulated scientific output."""
import json
import os
import sys
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

import pytest

PKG=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(PKG/"scripts"))
from origin_figures import extract_panel,scan
from scientific_ppt import plan_request,run_request

DECK=PKG.parent/"docs/gallery/output/xas/figure.pptx"
PROJECT=DECK.parent/"projects/panel_xanes.opju"
COLORS=["#0072B2","#D55E00","#009E73"]
NAMES=["PanelData_B","PanelData_C","PanelData_D"]
Q="把已保存的 Origin 工程中这组曲线的配色按顺序改为 #0072B2、#D55E00、#009E73，保留原始数据和图例"
SPEC={"graph":"Graph1","layer":0,"group_palette":{"datasets":NAMES,"colors":COLORS}}
H=lambda p:sha256(p.read_bytes()).hexdigest()


@pytest.fixture
def project(tmp_path):
    project=tmp_path/"from-embedded.opju"
    pin=scan(DECK)["1/xanes"]["contents_sha256"]
    extract_panel(DECK,"1/xanes",pin,project)
    assert H(project)==pin and project.read_bytes().startswith(b"CPYUA")
    return project


@pytest.mark.parametrize("spec",[
    {"graph":"Graph1","x":{"range":[8950,9000,10]}},
    {"graph":"Graph1","plots":[{"index":0,"dataset":NAMES[0],"color":COLORS[0]}]},
    SPEC|{"group_palette":{"datasets":NAMES,"colors":COLORS[::-1]}},
    SPEC|{"legend":{"left":10}},
    SPEC|{"groups":[]},
    SPEC|{"source_sha256":H(PROJECT)},  # standalone/embedded snapshots are not identical
    SPEC|{"linked":True},
    {"changes":[SPEC,SPEC|{"graph":"AnotherGraph"}]},
    SPEC|{"group_palette":{"datasets":NAMES[:-1],"colors":COLORS}},
    {"graph":"Graph1","changes":[{"group_palette":{"datasets":NAMES,"colors":[None]*3}}]},
    ["not an edit object"],
])
def test_mismatched_attached_patch_never_reaches_native_edit(tmp_path,project,spec):
    pin=H(project);side=tmp_path/"old.json";side.write_text(json.dumps(spec));out=tmp_path/"new.opju"
    with patch("origin_projects.edit") as edit,patch("origin_figures.inventory") as inspect:
        plan=plan_request(Q,sources=[project,side])
        b=plan["source_binding"]
        assert b["state"]=="invalid_supplied_input" and b["input_issue"] and b["source_sha256"]==pin
        state=run_request(Q,sources=[project,side],destination=out,allow_host=True)
        assert state["status"]=="needs_input" and not edit.called and not inspect.called
    assert not out.exists() and H(project)==pin


@pytest.mark.parametrize("q",[
    Q.replace("保留原始数据和图例","附带生成一个放大圈"),
    Q.replace("保留原始数据和图例","同时调整线宽为 2 pt"),
    Q.replace("#0072B2","#0072B2FF"),
    Q.replace("#009E73","#GGEEFF"),
])
def test_noncolor_operations_or_invalid_rgb_not_silently_discarded(q,tmp_path,project):
    side=tmp_path/"palette.json";side.write_text(json.dumps(SPEC));out=tmp_path/"new.opju"
    with patch("origin_projects.edit") as edit,patch("origin_figures.inventory") as inspect:
        result=run_request(q,sources=[project,side],destination=out,allow_host=True)
        assert result["status"]!="succeeded" and not edit.called and not inspect.called
    assert not out.exists()


@pytest.mark.parametrize("wrapper",[False,True])
def test_matching_selector_keeps_dataset_names_order_and_pins_the_actual_project(tmp_path,project,wrapper):
    colors=[c.lower() for c in COLORS]
    layer={"layer":0,"group_palette":{"colors":colors,"datasets":NAMES}}
    config={"graph":"Graph2","changes":[layer]} if wrapper else {"graph":"Graph2",**layer}
    f=tmp_path/"checked.json";f.write_text(json.dumps(config|{"source_sha256":H(project)}))
    out=tmp_path/"result.opju"
    q="将保存好的 OPJU 工程中的曲线组色表按顺序批量换成 "+"/".join(colors)+"，保持其他图页、原始数据和原生图例不变"
    with patch("origin_projects.edit",side_effect=RuntimeError("test: stopping at native boundary")) as edit:
        b=plan_request(q,sources=[project,f])["source_binding"]
        assert b["missing_inputs"]==["allow_host"] and b["parameters"]["ordered_colors"]==COLORS
        assert b["parameters"]["selection"]=={"graph":"Graph2","layer":0,"datasets":NAMES}
        assert run_request(q,sources=[project,f],destination=out)["status"]=="needs_input" and not edit.called
        st=run_request(q,sources=[project,f],destination=out,allow_host=True)
        assert st["status"]=="failed" and "native boundary" in st["nodes"][2]["error"]
        source,handed,destination=edit.call_args.args
        assert source==project and handed==dict(graph="Graph2",**layer,source_sha256=H(project)) and destination==out
        assert not out.exists()
    assert f.read_text()==json.dumps(config|{"source_sha256":H(project)})


def test_saved_opju_receipt_never_invents_group_or_claims_ole_writeback(project):
    pin=H(project);deckpin=H(DECK)
    with patch("origin_figures.inventory",side_effect=AssertionError("discovery must not start Origin")):
        b=plan_request(Q,sources=[project])["source_binding"]
        assert b["missing_inputs"]==["allow_host"] and b["parameters"]["ordered_colors"]==COLORS
        assert b["source_sha256"]==pin and "inventory required" in b["parameters"]["selection"]
        assert "no PPT or OLE write-back" in b["delivery_boundary"]
        nofile=plan_request(Q)["source_binding"]
        assert set(nofile["missing_inputs"])=={"source","allow_host"}
        wrong=plan_request(Q,sources=[DECK])["source_binding"]
        assert wrong["state"]=="invalid_supplied_input" and "not a PPTX" in wrong["input_issue"]
    assert H(project)==pin and H(DECK)==deckpin


def test_ordinary_manual_axis_edit_policy_is_unchanged(tmp_path,project):
    spec={"graph":"Graph1","x":{"range":[8950,9000,10]}}
    side=tmp_path/"range.json";side.write_text(json.dumps(spec))
    with patch("origin_projects.edit",side_effect=RuntimeError("test stop")) as edit:
        st=run_request("调整 Origin 工程中曲线的坐标范围",sources=[project,side],
                       destination=tmp_path/"new.opju",allow_host=True)
        assert st["metadata"]["route"]=="origin_curve_style" and edit.call_args.args[1]==spec


@pytest.mark.parametrize("variant",["same","wrong-page","wrong-order","multiple-pages","multiple-groups"])
def test_unpinned_selector_must_match_live_unique_inventory(tmp_path,project,variant):
    # Adapter tests only the handoff boundary, not the grouping of the archived sample.
    cfg=json.loads(json.dumps(SPEC));side=tmp_path/"prior.json";out=tmp_path/"new.opju"
    records=[{"graph":"Graph1","layers":[{"layer":0,"parent_layer":None,"plots":NAMES,"groups":[NAMES]}]}]
    if variant=="wrong-page":cfg["graph"]="OtherGraph"
    if variant=="wrong-order":cfg["group_palette"]["datasets"]=NAMES[::-1]
    if variant=="multiple-pages":records += [records[0]|{"graph":"OtherGraph"}]
    if variant=="multiple-groups":records[0]["layers"][0]["groups"]=[NAMES[:2],NAMES[2:]]
    side.write_text(json.dumps(cfg))
    with patch("origin_figures.inventory",return_value=records) as native_inventory, patch(
            "origin_projects.edit",side_effect=RuntimeError("test stop before edit")) as native_edit:
        receipt=plan_request(Q,sources=[project,side])["source_binding"]
        assert receipt["parameters"]["selection_basis"].startswith("unpinned")
        assert not native_inventory.called and not native_edit.called
        st=run_request(Q,sources=[project,side],destination=out,allow_host=True)
        native_inventory.assert_called_once_with(project)
        assert st["status"]=="failed" and not out.exists()
        if variant=="same":
            assert native_edit.call_args.args[1]==SPEC|{"source_sha256":H(project)}
        else:
            assert not native_edit.called
            assert ("unique group" if variant in {"wrong-page","wrong-order"} else "Cannot identify") in st["nodes"][2]["error"]


@pytest.mark.parametrize(("template","complete"),[
    ("把 Origin 里这一组曲线的颜色按顺序改成 {rgb}",True),
    ("把 Origin 工程内这组曲线配色依次改为 {rgb}",True),
    ("Origin 图中 Graph2 的同一组曲线请用组色表替换为 {rgb}",False),
    ("Origin 图：请将这几条曲线的组配色批量调整成 {rgb}",False),
    ("在之前的 Origin 工程里，给这些谱线按组换色：{rgb}",False),
    ("将 {rgb} 用于 Origin 图内这组曲线的配色",False),
    ("请将 Origin 中这一组谱线的颜色分别调成下面这三个颜色：{rgb}",False),
])
def test_nearby_explicit_group_color_action_cannot_fall_through_to_old_axis_json(tmp_path,project,template,complete):
    q=template.format(rgb="、".join(COLORS))
    axis=tmp_path/"old.json";axis.write_text(json.dumps({"graph":"Graph1","x":{"range":[0,10,2]}}))
    out=tmp_path/"new.opju"
    with patch("origin_projects.edit") as edit,patch("origin_figures.inventory") as inventory:
        b=plan_request(q,sources=[project,axis])["source_binding"]
        assert b["state"]=="invalid_supplied_input" and b["input_issue"]
        assert b["parameters"]["ordered_colors"]==(COLORS if complete else None)
        st=run_request(q,sources=[project,axis],destination=out,allow_host=True)
        assert st["status"]=="needs_input" and not edit.called and not inventory.called and not out.exists()
    # Less-specific detection is refusal only, even without an attached JSON.
    if not complete:
        assert run_request(q,sources=[project],destination=out,allow_host=True)["status"]=="needs_input"


def test_contextual_old_group_palette_is_not_an_order_to_change_it(tmp_path,project):
    q="只调整 Origin 工程中曲线的坐标范围；这组曲线的现有色表是 "+ "、".join(COLORS)
    spec={"graph":"Graph1","x":{"range":[0,10,2]}}
    side=tmp_path/"range.json";side.write_text(json.dumps(spec))
    with patch("origin_projects.edit",side_effect=RuntimeError("test stop")) as edit:
        plan=plan_request(q,sources=[project,side]); assert plan.get("source_binding",{}).get("mode")!="origin_saved_group_palette"
        st=run_request(q,sources=[project,side],destination=tmp_path/"new.opju",allow_host=True)
        assert st["metadata"]["route"]=="origin_curve_style" and edit.call_args.args[1]==spec


@pytest.mark.skipif(sys.platform != "win32" or os.environ.get("SPI_TEST_PRIVATE_ORIGIN") != "1",
                    reason="requires explicitly authorized private Windows OriginPro")
def test_actual_saved_project_palette_round_preserves_linked_legend_and_all_cells(tmp_path):
    import numpy as np
    from origin_legend import legend_rows
    from origin_native import prepare, reopen, table, verify_table
    from origin_series import native_line_group
    from origin_session import origin_session

    csv=PKG.parent/"docs/gallery/xas-study/xanes.csv"
    before=tmp_path/"original.opju"; after=tmp_path/"new.opju"
    panel={"id":"spectra","kind":"line","axes":["Photon energy (eV)","Normalized absorption"],
           "legend":"auto","group_curves":"require"}
    with origin_session() as op:
        original,_=prepare(op,panel,csv,before,{"colors":["#110011","#226644","#3344CC"]},{},native_only=True)
        graph_name=original.name
        legend=original[0].label("Legend").text
        assert len(legend_rows(panel,legend))==3
    old_sha=H(before)
    selector=tmp_path/"selector.json"
    selector.write_text(json.dumps(SPEC|{"graph":graph_name,"source_sha256":old_sha}))
    st=run_request(Q,sources=[before,selector],destination=after,allow_host=True)
    assert st["status"]=="succeeded",st["nodes"]
    with origin_session() as op:
        actual=reopen(op,after,graph_name)
        native_line_group(op,actual,{"datasets":NAMES,"colors":COLORS},verify=True)
        assert [p.group for p in actual[0].plot_list()]==[1,2,2]
        assert actual[0].label("Legend").text==legend
        columns,values=table(csv,{})
        assert values.shape==(270,4) and len(columns)==4
        np.testing.assert_array_equal(verify_table(op,csv,panel,return_values=True),values)
        native_line_group(op,reopen(op,before,graph_name),panel["native_line_group"],verify=True)
    assert H(before)==old_sha


def test_no_source_brief_requires_the_project_and_host_not_a_duplicate_patch(tmp_path):
    import subprocess
    q = '把已有的 Origin 工程里的这组曲线配色依次改为 #136F63、#A64452，保留原始数据和原生图例'
    command = [sys.executable, str(PKG/'scripts/scientific_ppt.py'), '--brief', '--request', q]
    brief = json.loads(subprocess.run(command, cwd=tmp_path, check=True, capture_output=True).stdout)
    binding = brief['source_binding']
    assert brief['entry'] == 'scripts/scientific_ppt.py' and 'candidates' not in brief
    assert binding['state'] == 'needs_input' and binding['parameters']['ordered_colors'] == ['#136F63', '#A64452']
    assert set(brief['missing_inputs']) == {'source', 'allow_host'}
    assert 'private Windows OriginPro' in brief['required_inputs'] and not list(tmp_path.iterdir())
    out = tmp_path/'new.opju'
    run = subprocess.run(command + ['--execute', '--output', str(out)], cwd=tmp_path, capture_output=True)
    j = json.loads(run.stdout)
    assert run.returncode and j['status'] == 'needs_input' and j['result'] is None and not out.exists()
