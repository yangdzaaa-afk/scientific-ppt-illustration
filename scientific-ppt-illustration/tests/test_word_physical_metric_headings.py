# SPDX-License-Identifier: MIT
"""Two potentials can match numerically at the wrong Excel/Word coordinates."""
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
import json
import sys

from docx import Document
from openpyxl import Workbook
import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from scientific_ppt import main
from manuscript_review import evaluate

Q="把正文、SI 和 Excel 数据放在一起做联合审查，核对实验数值和表格列的指标归属，不修改原件。"
SRC=["Onset potential (V vs RHE)","Half-wave potential (V vs RHE)"]
hashes=lambda paths:{p.name:sha256(p.read_bytes()).hexdigest() for p in paths}


def setup_case(tmp,heads,values,source=SRC,refs=("0.750","0.810")):
    b=Workbook();s=b.active;s.title="Scans";s.append(["Sample",*source]);s.append(["OX-A",*map(float,refs)])
    b.save(tmp/"source.xlsx")
    for name,labels,nums in (("main",source,refs),("SI",heads,values)):
        d=Document();d.add_paragraph("Figure 1. Synthetic study.", "Caption")
        t=d.add_table(rows=2,cols=3)
        for row,data in zip(t.rows,([ "Sample", *labels ], ["OX-A", *nums]),strict=True):
            for c,v in zip(row.cells,data,strict=True):c.text=str(v)
        d.save(tmp/(name+".docx"))
    checks=[{"id":k,"reference":{"source":"data","sheet":"Scans","unit_cell":c+"1","cell":c+"2"},
             "observations":[{"document":name,"table":1,"row":2,"column":n,"unit_row":1} for name in ("main","SI")]}
            for n,(k,c) in enumerate(zip(source,"BC",strict=True),2)]
    return {"sources":{"data":"source.xlsx"},"objects":{"case":{"inputs":["data"]}},
            "documents":{k:{"source":k+".docx"} for k in ("main","SI")},"quantities":checks}


def run_cli(tmp,cfg,capsys):
    manifest=tmp/"manifest.json";manifest.write_text(json.dumps(cfg,ensure_ascii=False))
    pins=hashes(tmp.iterdir());out=tmp/"audit.json"
    main(["--execute","--brief","--request",Q,"--source",str(manifest),"--audit-json",str(out)])
    assert json.loads(capsys.readouterr().out)["route"]=="manuscript_review"
    assert {p.name for p in tmp.iterdir()}=={*pins,"audit.json"}
    assert hashes([tmp/p for p in pins])==pins
    return json.loads(out.read_bytes())["checks"]["quantities"]


@pytest.mark.parametrize("headers_swapped, values, expected_num",[
    (True, ("750","810"), "found"),        # same numeric coordinates, wrong metric
    (True, ("810","750"), "different"),    # real columns reordered, do not silently follow them
    (False,("750","810"), "found"),        # source V and authored mV are a legitimate conversion
    (False,("810","750"), "different"),    # actual discrepancy in the same metric
])
def test_si_bound_columns_compare_names_separately_from_unit_conversion(tmp_path,capsys,headers_swapped,values,expected_num):
    labels=[h.replace("(V vs RHE)", "[mV vs RHE]") for h in SRC]
    if headers_swapped:labels.reverse()
    cfg=setup_case(tmp_path,labels,values)
    for i,rec in enumerate(run_cli(tmp_path,cfg,capsys)):
        base,obs=rec["observations"]
        assert base["status"]=="found" and obs["document"]=="SI" and (obs["row"],obs["column"])==(2,i+2)
        if headers_swapped:
            assert rec["status"]=="review" and obs["status"]=="unverified_table_metric_heading"
            assert obs["coordinate_comparison"]==expected_num and obs["metric_headings"]=={"source":SRC[i],"observation":labels[i]}
        else:
            assert obs["status"]==expected_num and "metric_headings" not in obs
            assert rec["status"]==("found" if expected_num=="found" else "review")
        assert Decimal(obs["converted"])==Decimal(values[i])/1000
        assert obs["evidence_scope"]=="declared_coordinates_only"


@pytest.mark.parametrize("source,word,expect",[
    ("Charging current (mA)", "Leakage current [μA]", "unverified_table_metric_heading"),
    ("Hold time (s)", "Interval [ms]", "unverified_table_metric_heading"),
    ("Sample temperature (K)", "Sample temperature [°C]", "different"),
    ("Onset potential (V vs RHE)","Half-wave potential (mV vs SHE)", "unit_mismatch"),
    ("Condition A (V)","Condition B (mA)", "unit_mismatch"),
    ("Onset potential (V vs RHE)","Eon (mV vs RHE)","unverified_table_metric_heading"),
    ("Potential at t=10 s (V)","Potential at t=20 s (V)","unverified_table_metric_heading"),
    ("(V)","Half-wave potential (mV)", "found"), # unit alone cannot establish a metric
])
def test_physical_metric_and_reference_boundaries(tmp_path,source,word,expect):
    cfg=setup_case(tmp_path,[word,SRC[1]],["750",".810"],source=[source,SRC[1]])
    rec=evaluate(cfg,root=tmp_path)["checks"]["quantities"][0];obs=rec["observations"][1]
    assert obs["status"]==expect
    if expect=="unit_mismatch":assert not {"difference","converted","coordinate_comparison"} & obs.keys()
    if expect=="found":assert obs["evidence_scope"]=="declared_coordinates_only" and not obs.get("metric_headings")


def test_named_search_still_requires_exact_declared_source_labels(tmp_path):
    labels=[h.replace("(V vs RHE)","(mV vs RHE)") for h in SRC]
    cfg=setup_case(tmp_path,labels,["750","810"])
    r=cfg["quantities"][0]
    r["reference"]["identity"]={"object_cell":"A2","object":"OX-A","object_header":"Sample","metric_header":SRC[0]}
    r["observations"]=[{"document":n,"table":1,"unit_row":1,"match":"source_labels"} for n in ("main","SI")]
    vals=evaluate(cfg,root=tmp_path)["checks"]["quantities"][0]["observations"]
    assert vals[0]["status"]=="found" and vals[1]["status"]=="unverified_word_table_identity"
