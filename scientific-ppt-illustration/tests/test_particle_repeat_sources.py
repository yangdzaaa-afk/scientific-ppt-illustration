# SPDX-License-Identifier: MIT
"""Source identity and measurement units for separate, unpooled particle-run frequencies."""
import csv
import json
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pytest
from PIL import Image

import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from origin_native import table
from scientific_ppt import plan_request,run_request
from visual_micro import run
from task_router import route

Q="比较多次独立重复的粒径分布，按相同分箱分别输出各组频率，不合并样本。"
H=lambda p:sha256(p.read_bytes()).hexdigest()
def dump(p,obj):p.write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding="utf-8");return p

def sample(base,key,radii,unit="nm",step=2.,threshold=100,bright=255):
    y,x=np.ogrid[:64,:86];a=np.zeros((64,86),np.uint8);areas=[]
    for j,r in enumerate(radii):
        mask=(x-10-j*17)**2+(y-25)**2<=r*r;a[mask]=bright;areas.append(int(mask.sum()))
    img=base/(key+".png");Image.fromarray(a).save(img)
    out=base/key
    run(dump(base/(key+".json"),dict(mode="particles",source=img.name,threshold=threshold,
                                     step=step,unit=unit)),out)
    p=out/"particles.csv";assert H(p)==json.loads((out/"measurements.json").read_text())["particle_table_sha256"]
    new=out/(key+"-diameters.csv");new.write_bytes(p.read_bytes())
    return str(new.relative_to(base)),2*np.sqrt(np.array(areas)/np.pi)*step


def recipe(paths,unit="nm"):
    return {"mode":"repeats","diameter_unit":unit,"bins":[0,10,15,20,30],
            "replicates":[{"name":f"field-{i+1}","source":p} for i,p in enumerate(paths)]}


@pytest.mark.parametrize("q",[Q,"按显微图配置，汇总各组独立重复实验的粒径分布，采用共同分箱逐组计算百分比。"])
def test_exact_common_bins_keep_unequal_run_counts_and_origin_columns(tmp_path,q):
    a,da=sample(tmp_path,"first",[2,4]);b,db=sample(tmp_path,"other",[3,4,5,6])
    cfg=recipe([a,b]);f=dump(tmp_path/"sources.json",cfg);out=tmp_path/"results"
    before={k:H(k) for k in tmp_path.rglob("*") if k.is_file()}
    plan=plan_request(q,sources=[f]);bind=plan["source_binding"]
    assert bind["mode"]=="particle_repeat_frequencies" and bind["source_sha256"]==H(f)
    assert bind["state"]=="bound_not_executed" and bind["parameters"]["replicates"]==["field-1","field-2"]
    result=run_request(q,sources=[f],destination=out)
    assert result["status"]=="succeeded" and result["metadata"]["route"]=="microscopy"
    report=json.loads((out/"measurements.json").read_text());assert report["counts"]==[2,4]
    for row,path in zip(report["repeat_sources"],[a,b],strict=True):
        assert row["unit_basis"]=="matched_particle_report" and row["table_sha256"]==H(tmp_path/path)
        assert row["report_sha256"]==H(tmp_path/row["measurement_report"])
    g=json.loads((out/"request.json").read_text())["figures"][0]["panels"][0]
    headers,curves=table(out/g["source"],g)
    assert headers==["Diameter","field-1","field-2"] and g["axes"]==["Equivalent diameter (nm)","Bin frequency (%)"]
    assert set(p.name for p in out.iterdir())=={"request.json","Repeats.csv","measurements.json"}
    np.testing.assert_array_equal(curves[:,0],[5,12.5,17.5,25])
    for i,expected in enumerate([da,db],1):
        counts,_=np.histogram(expected,bins=cfg["bins"])
        np.testing.assert_array_equal(curves[:,i],counts*100/len(expected))
    assert result["artifacts"]["result_1"]["metadata"]["report"]["native_figure_created"] is False
    assert all(H(k)==pin for k,pin in before.items())


@pytest.mark.parametrize("kind",["mixed-unit","declared-unit","same-table","copied-table","same-acquisition",
                                 "changed-table","changed-report-unit","unknown-report","invalid-image-digest",
                                 "ambiguous-legacy-renamed","unknown-stat","missing-file","duplicate-name"])
def test_conflicts_or_pseudorepeats_never_publish(tmp_path,kind):
    a,_=sample(tmp_path,"first",[2,4]);b,_=sample(tmp_path,"other",[3,4,5,6],
        unit="µm" if kind=="mixed-unit" else "nm",step=.002 if kind=="mixed-unit" else 2)
    cfg=recipe([a,b]);meta=tmp_path/"other/measurements.json";m=json.loads(meta.read_text())
    if kind=="declared-unit":cfg["replicates"][1]["unit"]="µm"
    if kind=="same-table":cfg["replicates"][1]["source"]=a
    if kind=="copied-table":
        copy=tmp_path/"duplicate.csv";copy.write_bytes((tmp_path/a).read_bytes());cfg["replicates"][1]["source"]=copy.name
    if kind=="same-acquisition":
        # Two genuinely computed tables with different rows derived from the same image.
        extra=tmp_path/"different-mask";run(dump(tmp_path/"different-mask.json",
            {"mode":"particles","source":"first.png","threshold":100,"step":2,"unit":"nm","min_pixels":25}),extra)
        cfg["replicates"][1]["source"]="different-mask/particles.csv"
        assert H(tmp_path/a)!=H(extra/"particles.csv")
    if kind=="changed-table":
        with (tmp_path/b).open("ab") as fp:fp.write(b"\n")
    if kind=="changed-report-unit":dump(meta,m|{"length_unit":"mm"})
    if kind=="unknown-report":dump(meta,{"input":{"mode":"profile"},"length_unit":"mm"})
    if kind=="invalid-image-digest":m["sources"][m["input"]["source"]]="invalid";dump(meta,m)
    if kind=="ambiguous-legacy-renamed":m.pop("particle_table_sha256");dump(meta,m)
    if kind=="unknown-stat":cfg["error_model"]="SEM"
    if kind=="missing-file":cfg["replicates"][1]["source"]="missing.csv"
    if kind=="duplicate-name":cfg["replicates"][1]["name"]="field-1"
    cfgpath=dump(tmp_path/"job.json",cfg);pins={p:H(p) for p in tmp_path.rglob("*") if p.is_file()}
    out=tmp_path/"not-created";r=run_request(Q,sources=[cfgpath],destination=out,allow_host=True)
    assert r["status"] in {"failed","needs_input"} and not out.exists() and not r["deliverable_ready"]
    assert all(H(p)==h for p,h in pins.items())


def test_equal_table_bytes_with_distinct_calibrated_acquisitions_are_not_forced_apart(tmp_path):
    a,_=sample(tmp_path,"capture1",[2,4],bright=255)
    b,_=sample(tmp_path,"capture2",[2,4],bright=180)
    assert H(tmp_path/a)==H(tmp_path/b) and H(tmp_path/'capture1.png')!=H(tmp_path/'capture2.png')
    out=tmp_path/"r";run(dump(tmp_path/"j.json",recipe([a,b])),out)
    m=json.loads((out/"measurements.json").read_text())
    assert len({s['recorded_image_sha256'] for s in m['repeat_sources']})==2


def test_legacy_canonical_and_external_declarations_are_never_called_verified(tmp_path):
    a,_=sample(tmp_path,"first",[2,4],unit="μm",step=.002)
    b,_=sample(tmp_path,"other",[3,4],unit="µm",step=.002)
    m=tmp_path/"first/measurements.json";d=json.loads(m.read_text());d.pop("particle_table_sha256");dump(m,d)
    d=tmp_path/"external.csv";d.write_bytes((tmp_path/b).read_bytes())
    cfg=recipe(["first/particles.csv",d.name],unit="μm"); cfg["bins"]=[0,.01,.03]
    for declared in [True,False]:
        if declared:cfg["replicates"][1]["unit"]="µm"
        else:cfg["replicates"][1].pop("unit")
        out=tmp_path/str(declared);run(dump(tmp_path/"job.json",cfg),out)
        inf=json.loads((out/"measurements.json").read_text())["repeat_sources"]
        assert [i["unit_basis"] for i in inf]==["legacy_adjacent_report","replicate_declaration" if declared else "common_unit_declaration"]


@pytest.mark.parametrize("mutation",["config","table","report"])
def test_change_between_processing_and_publish_is_refused(tmp_path,mutation):
    a,_=sample(tmp_path,"first",[2,4]);b,_=sample(tmp_path,"other",[3,4]);f=dump(tmp_path/"j.json",recipe([a,b]))
    import visual_micro
    real=visual_micro.make
    def changing(*args):
        real(*args)
        path={"config":f,"table":tmp_path/a,"report":tmp_path/"first/measurements.json"}[mutation]
        with path.open("ab") as fp:fp.write(b" ")
    with patch("visual_micro.make",side_effect=changing),pytest.raises(ValueError,match="changed during preparation"):
        run(f,tmp_path/"never")
    assert not (tmp_path/"never").exists()


@pytest.mark.parametrize("kind",["image-job","raw-only","extra-attachment","ask-to-pool","ask-ci","ask-ppt","assemble"])
def test_repeats_request_does_not_consume_image_job_more_statistics_or_native_render(tmp_path,kind):
    a,_=sample(tmp_path,"first",[2,4]);b,_=sample(tmp_path,"other",[3,4]);cfg=recipe([a,b])
    if kind=="image-job":cfg={"mode":"image","source":"first.png"}
    paths=[dump(tmp_path/"job.json",cfg)];q=Q
    if kind=="raw-only":paths=[tmp_path/a,tmp_path/b]
    if kind=="extra-attachment":paths.append(tmp_path/"unknown.json");paths[-1].write_text("{}")
    if kind=="ask-to-pool":q=q.replace("不合并样本","同时合并所有样本")
    if kind=="ask-ci":q=q.replace("不合并样本","还要 95% 置信区间")
    out=tmp_path/("r.pptx" if kind=="ask-ppt" else "r")
    st=run_request(q,sources=paths,destination=out,assemble=kind=="assemble",allow_host=True)
    assert st["status"]=="needs_input" and not out.exists()


def test_no_repeat_capture_of_other_tasks():
    for q in ["把这张参考图重绘为可编辑 PPT","请用 Origin 整理原始数据并计算误差棒",
              "只读盘点 TEM 图里的比例尺","重复测量的 CV 曲线用线条分组配色"]:
        assert "per_repeat_particle_frequencies" not in route(q).get("matched_triggers",[])
