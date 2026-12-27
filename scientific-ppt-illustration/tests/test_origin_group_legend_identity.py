# SPDX-License-Identifier: MIT
"""Verify the source-to-native-long-name boundary, not a simulated Origin graph."""
import csv
from hashlib import sha256
import json
from pathlib import Path
import struct
import sys

from openpyxl import Workbook
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from origin_native import origin_text, table
from origin_series import line_group_spec
from scientific_ppt import main

Q = "用 Origin 在同一图层绘制原生分组折线，{}第一列为 X，其余列为 Y，纵轴为“Response (mV)”，组内批量换色，按源列顺序使用 #437589、#A35641"
EMBED = "，并作为可编辑 Origin 对象嵌入新建 PPT，保留原始数据和图例"
ROWS = [(0,23,6),(.75,21,8),(.75,18,11),(4,13,12)]
NUMBERS = sha256(b"".join(struct.pack("<3d", *r) for r in ROWS)).hexdigest()


def cli(capsys, request, path, *flags):
    try:
        main(["--request",request,"--source",str(path),"--brief",*flags])
    except SystemExit as exc:
        assert exc.code == 2
    return json.loads(capsys.readouterr().out)


def text_table(path, labels):
    with path.open("w", encoding="utf8", newline="") as f:
        csv.writer(f, delimiter="\t" if path.suffix==".tsv" else ",").writerows(
            [("Offset (mm)",*labels),*ROWS])
    return path


@pytest.mark.parametrize(("labels","native"), [
    (("Stage₁","Stage_{1}"),r"Stage\-(1)"),
    (("Band^{12}","Band¹²"),r"Band\+(12)"),
    ((r"Probe\-(2)","Probe₂"),r"Probe\-(2)"),
])
@pytest.mark.parametrize("embed", [False,True])
def test_identical_native_y_names_refused_before_project_or_ole(tmp_path,capsys,labels,native,embed):
    path=text_table(tmp_path/("data.tsv" if embed else "data.csv"),labels)
    before=path.read_bytes();q=Q.format("")+(EMBED if embed else "")
    assert labels[0]!=labels[1] and [origin_text(x) for x in labels]==[native,native]
    info=cli(capsys,q,path)
    assert not info["source_binding"].get("table") and "panel" not in info.get("parameters",{})
    missing=str(info["missing_inputs"])
    assert all(s in missing for s in ("第 2 列","第 3 列","同一 Origin 系列长名称"))
    out=tmp_path/("bundle" if embed else "new.opju")
    stop=cli(capsys,q,path,"--execute","--allow-host","--output",str(out))
    assert stop["status"]=="needs_input" and stop["result"] is None and not stop["errors"]
    assert "同一 Origin 系列长名称" in str(stop["missing"]) and not out.exists()
    assert path.read_bytes()==before
    # A generic, non-grouped table inspection still returns the two exact source strings.
    assert table(path,{})[0][1:]==list(labels)


@pytest.mark.parametrize(("labels","native"), [
    (("Stage₁","Stage1"),[r"Stage\-(1)","Stage1"]),
    (("Band^{2}","Band_{2}"),[r"Band\+(2)",r"Band\-(2)"]),
    (("state A","state a"),["state A","state a"]),
])
def test_distinct_native_binding_preserves_values_palette_and_legend_order(tmp_path,capsys,labels,native):
    path=text_table(tmp_path/"data.csv",labels);before=path.read_bytes()
    q=Q.format("")+EMBED
    result=cli(capsys,q,path);b=result["source_binding"];p=b["parameters"]
    assert result["missing_inputs"]==["allow_host"] and p["series_in_source_order"]==list(labels)
    assert b["source_sha256"]==sha256(before).hexdigest()
    assert b["table"]=={"columns":["Offset (mm)",*labels],"rows":4,"numbers_sha256":NUMBERS}
    assert [origin_text(x) for x in p["series_in_source_order"]]==native and p["delivery"]=="embedded_origin_bundle"
    bind=[{"x":0,"y":j,"yerr":-1} for j in (1,2)]
    assert line_group_spec(p["panel"],bind,p["panel"]["colors"])=={
        "datasets":["PanelData_B","PanelData_C"],"colors":["#437589","#A35641"]}
    out=tmp_path/"not-made"
    stop=cli(capsys,q,path,"--execute","--output",str(out))
    assert stop["status"]=="needs_input" and "allow_host" in str(stop["missing"])
    assert not out.exists() and path.read_bytes()==before


def test_excel_display_condition_and_sheet_scope(tmp_path,capsys):
    # The bad pair is not duplicate text in the workbook. The first label
    # originates in a formatted numerical condition, then both are encoded for Origin.
    p=tmp_path/"source.xlsx";book=Workbook();bad=book.active;bad.title="Revisit"
    good=book.create_sheet("Reviewed")
    for sh,last in ((bad,"3 X^{2}"),(good,"3 X2")):
        sh.append(["Offset (mm)",3,last]);sh["B1"].number_format='0" X²"'
        for r in ROWS:sh.append(r)
    book.save(p);book.close();before=p.read_bytes()
    blocked=cli(capsys,Q.format("只用工作表“Revisit”，"),p)
    assert "同一 Origin 系列长名称" in str(blocked["missing_inputs"]) and "table" not in blocked["source_binding"]
    ok=cli(capsys,Q.format("只用工作表“Reviewed”，"),p)
    b=ok["source_binding"];assert b["parameters"]["series_in_source_order"]==["3 X²","3 X2"]
    assert b["table"]["numbers_sha256"]==NUMBERS and b["table"]["sheet"]=="Reviewed"
    assert p.read_bytes()==before


def test_x_axis_is_not_a_legend_entry(tmp_path,capsys):
    p=tmp_path/"different-roles.csv"
    p.write_text("Stage_{1},Stage₁,Other\n0,5,7\n2,7,6\n",encoding="utf8")
    info=cli(capsys,Q.format(""),p)
    assert info["missing_inputs"]==["allow_host"]
    assert info["parameters"]["series_in_source_order"]==["Stage₁","Other"]


def test_old_aliased_group_receipt_cannot_corroborate_its_own_long_names():
    from origin_figures import _check_embedded_line_group
    bound={"table":{"columns":["Position","Port₁","Port_{1}"],"numbers_sha256":NUMBERS}}
    panel={"group_curves":"require","kind":"line","native_line_group":{"datasets":["PanelData_B","PanelData_C"],
        "colors":["#437589","#A35641"]},"check":{"numbers_sha256":NUMBERS}}
    # No shell, graph or adapter. The declared strings already disprove uniqueness
    # before a native sheet can be consulted. Passing this is not host readback.
    with pytest.raises(ValueError,match="同一 Origin 系列长名称"):
        _check_embedded_line_group(None,None,panel,bound)
