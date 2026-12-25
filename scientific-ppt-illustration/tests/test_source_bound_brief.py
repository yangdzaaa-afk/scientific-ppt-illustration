# SPDX-License-Identifier: MIT
"""Brief CLI and advisory plan describe the source-aware executor without running it."""
import hashlib
import json
from pathlib import Path
import sys
import pytest
from PIL import Image
from pptx import Presentation

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import scientific_ppt as cli

GRID = "把这四个 PPT 科研图合成一页 2×2 文章 Figure，保留原生对象"
XRD = "从 XRD 数据自动寻峰，标注晶面，做成可编辑 PPT，候选物相为 Fe，使用 Cu Kα 双线。"
XANES = "只核对这份 XANES 原始数据的吸收边，给我分析报告"
CUBE = "用 Cube 生成原生可编辑等值面，阈值0.21"


def brief(capsys, q, *paths):
    cli.main(["--request",q,"--brief"]+[v for p in paths for v in ("--source",str(p))])
    b=json.loads(capsys.readouterr().out)
    p=cli.plan_request(q,sources=list(paths))
    assert b.get("missing_inputs",[]) == p["route"]["support"]["missing_inputs"]
    assert all(p["source_binding"][k]==v for k,v in b["source_binding"].items())
    assert b["entry"] == "scripts/scientific_ppt.py" and "workflow" not in b
    return b

def ppt(path,n):
    p=Presentation()
    for _ in range(n):p.slides.add_slide(p.slide_layouts[6])
    p.save(path);return path

def table(path,header):
    path.write_text(header+"\n"+"\n".join(f"{20+i},{5+i}" for i in range(10)));return path


def test_panel_binding_preserves_order_scope_and_rejects_a_multi_slide_donor(tmp_path,capsys,monkeypatch):
    import native_panel_grid
    def no_build(*a,**k):pytest.fail("Discovery unexpectedly ran the assembler")
    monkeypatch.setattr(native_panel_grid,"build_grid",no_build)
    donors=[ppt(tmp_path/f"{i}.pptx",1) for i in range(4)]
    existing={x:x.read_bytes() for x in donors}
    p=brief(capsys,GRID,*donors)
    assert "recipe" not in json.dumps(p).lower() and "missing_inputs" not in p
    binding=p["source_binding"]
    assert binding["executor"] == "native_panel_grid.build_grid" and binding["source_count"]==4
    assert binding["parameters"]["rows"]==binding["parameters"]["columns"]==2
    assert binding["state"]=="bound_not_executed" and "--output" in binding["run_output"]
    assert all(x.read_bytes()==v for x,v in existing.items()) and set(tmp_path.iterdir())==set(donors)
    assert "received 3" in brief(capsys,GRID,*donors[:3])["missing_inputs"][0]
    ppt(donors[-1],2)
    assert "2 slides" in brief(capsys,GRID,*donors)["source_binding"]["input_issue"]
    donors[-1].write_text("not a presentation")
    assert brief(capsys,GRID,*donors)["source_binding"]["state"]=="invalid_supplied_input"


def test_cube_needs_level_only_when_not_supplied_and_keeps_source_options_bound(tmp_path,capsys):
    from test_native_cube_surface import supplied_cube
    f=supplied_cube(tmp_path);q="生成原生 Cube 等值面"
    assert "isovalue" in brief(capsys,q,f)["missing_inputs"][0]
    b=brief(capsys,CUBE,f)
    assert "missing_inputs" not in b and b["source_binding"]["parameters"]=={"level":.21}
    cfg=tmp_path/"source.json";cfg.write_text(json.dumps({"level":.21,"source_sha256":hashlib.sha256(f.read_bytes()).hexdigest()}))
    assert brief(capsys,q,f,cfg)["source_binding"]["parameters"]=={"level":.21}
    cfg.write_text(json.dumps({"level":.22,"source_sha256":"0"*64}))
    assert "SHA-256" in brief(capsys,CUBE,f,cfg)["source_binding"]["input_issue"]
    assert "original scalar" in brief(capsys,CUBE)["missing_inputs"][0]


def test_true_scan_inputs_and_candidate_radiation_are_not_missing(tmp_path,capsys):
    f=table(tmp_path/"scan.csv","2theta_deg,counts")
    b=brief(capsys,XRD,f)
    assert "missing_inputs" not in b and b["source_binding"]["table"]["rows"]==10
    assert b["source_binding"]["parameters"]=={"phases":["COD-9006588"],"radiation":"CuKa-doublet"}
    bad=brief(capsys,XRD.replace("，使用 Cu Kα 双线",""),f)
    assert bad["missing_inputs"][0].startswith("需要明确的辐射条件。")
    f=table(f,"2theta_rad,counts");b=brief(capsys,XRD,f)
    assert b["source_binding"]["input_issue"] and b["source_binding"]["state"]=="invalid_supplied_input"


def test_read_only_absorption_contract_has_no_fictitious_output_or_missing_table(tmp_path,capsys):
    f=table(tmp_path/"cu.csv","Energy_eV,absorption")
    b=brief(capsys,XANES,f)
    assert "missing_inputs" not in b and b["source_binding"]["run_output"]=="stdout; no --output"
    assert b["source_binding"]["parameters"]["question"]=="edge_shift"
    table(f,"Energy,absorption");assert "unit" in brief(capsys,XANES,f)["source_binding"]["input_issue"]
    table(f,"Energy_eV,counts");assert "not an absorption" in brief(capsys,XANES,f)["source_binding"]["input_issue"]


def test_reviewed_chemistry_scene_requires_the_actual_source(tmp_path,capsys):
    im=tmp_path/"r.png";Image.new("RGB",(120,80),"white").save(im)
    q="把图中的有机反应机理用原生PPT重绘，箭头与分子都可编辑"
    assert "reviewed" in brief(capsys,q,im)["missing_inputs"][0]
    cfg=tmp_path/"plan.json";cfg.write_text(json.dumps({"source":im.name,"sha256":'0'*64,"objects":[]}))
    assert "hash" in brief(capsys,q,im,cfg)["source_binding"]["input_issue"]


def test_periodic_distance_rule_is_distinct_from_coordinate_source(tmp_path,capsys):
    p=tmp_path/"POSCAR";p.write_text("salt\n1\n3 0 0\n0 3 0\n0 0 3\nNa Cl\n1 1\nDirect\n0 0 0\n.5 .5 .5\n")
    q="根据 POSCAR 画原生晶胞球棍图"
    b=brief(capsys,q,p)
    assert "distance" in b["missing_inputs"][0].lower() or "rods" in b["missing_inputs"][0]
    b=brief(capsys,q+"，Na–Cl 2.4–2.8 Å，仅晶胞内",p)
    assert b["source_binding"]["parameters"]["pairs"]==[["Cl","Na",2.4,2.8]]
    assert "missing_inputs" not in b


def test_bound_micrograph_brief_uses_real_calibration_and_distinguishes_revision(tmp_path,capsys,monkeypatch):
    from test_raw_micrograph import raster,Q
    import raw_micrograph
    pic=raster(tmp_path)
    src_bytes=pic.read_bytes()
    with monkeypatch.context() as patch:
        patch.setattr(raw_micrograph,"build",lambda *a,**k:pytest.fail("Discovery unexpectedly generated a micrograph"))
        binding=brief(capsys,Q,pic)["source_binding"]
    assert binding["state"]=="bound_not_executed"
    assert binding["executor"]=="raw_micrograph.build"
    assert binding["parameters"]["bar_nm"]==50 and binding["parameters"]["calibrated_nm_per_px"]==2
    assert binding["parameters"]["roi_px"]==[53,23,55,47]
    assert pic.read_bytes()==src_bytes and set(tmp_path.iterdir())=={pic}
    uncalibrated=raster(tmp_path,name="uncalibrated",tag=False)
    b=brief(capsys,Q,uncalibrated)
    assert b["source_binding"]["state"]=="needs_input" and "calibration" in b["missing_inputs"][0]
    folder=tmp_path/"result"
    assert cli.run_request(Q,sources=[pic],destination=folder)["status"]=="succeeded"
    deck=folder/"microscopy.pptx";before=deck.read_bytes()
    with monkeypatch.context() as patch:
        patch.setattr(raw_micrograph,"revise_bar",lambda *a,**k:pytest.fail("Discovery unexpectedly modified image labels"))
        b=brief(capsys,"把显微图总览的比例尺改为 25 nm",deck)
    assert b["source_binding"]["parameters"]["bar_nm"]==25 and b["source_binding"]["state"]=="bound_not_executed"
    assert deck.read_bytes()==before
