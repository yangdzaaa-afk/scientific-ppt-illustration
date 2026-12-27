# SPDX-License-Identifier: MIT
"""A raw Origin group binds one original Excel tab, including for an editable PPT handoff."""
from contextlib import nullcontext
from hashlib import sha256
import json
from pathlib import Path
import struct
import sys
from unittest.mock import MagicMock

import pytest
from openpyxl import Workbook

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from origin_figures import _check_embedded_line_group
from route_support import grouped_raw_request
from scientific_ppt import main,run_request

Q="用 Origin 在同一图层绘制原生分组折线，{}第一列为 X，其余列为 Y，纵轴为“开路电位 (V)”，组内批量换色"
EMBED="，并作为可编辑 Origin 对象嵌入新建 PPT，保留原始数据和图例"
HEAD=["Time (s)","Cycle 1","Cycle 2"]
ROWS=[(0,.752,.729),(2,.734,.701),(4,.707,.684)]
OTHER=[(0,.6,.5),(2,.4,.3),(4,.2,.1)]
def source(folder):
    path=folder/"acquisition.xlsx";b=Workbook();s=b.active;s.title="条件I"
    for name,rows in [("条件I",OTHER),("条件Ⅰ",ROWS)]:
        sheet=s if name==s.title else b.create_sheet(name)
        for row in [HEAD,*rows]:sheet.append(row)
    b.save(path);return path
def numbers(rows):return sha256(b"".join(struct.pack("<3d",*row) for row in rows)).hexdigest()


@pytest.mark.parametrize("name,rows",[("条件Ⅰ",ROWS),("条件I",OTHER)])
@pytest.mark.parametrize("embedded",[True,False])
def test_same_file_and_labels_but_distinct_exact_tab_and_original_coordinates(tmp_path,name,rows,embedded,monkeypatch,capsys):
    path=source(tmp_path);before=sha256(path.read_bytes()).hexdigest()
    q=Q.format(f"只用工作表“{name}”，")+(EMBED if embedded else "")
    main(["--source",str(path),"--request",q,"--brief"])
    b=json.loads(capsys.readouterr().out)["source_binding"]
    assert b["table"]=={"sheet":name,"columns":HEAD,"rows":3,"numbers_sha256":numbers(rows)}
    assert b["parameters"]["panel"]=={"kind":"line","group_curves":"require","axes":[HEAD[0],"开路电位 (V)"],"sheet":name}
    assert b["parameters"]["series_in_source_order"]==HEAD[1:] and b["source_sha256"]==before
    assert b["parameters"].get("delivery")==("embedded_origin_bundle" if embedded else None)
    # Real route, builder, prepare() and workbook read; stop at the call to create a host graph.
    invoked=[]
    def stop_before_host(op,src,item,opts,preset,*,parsed):
        h,data=parsed
        invoked.append((item["sheet"],h,data.tolist()))
        raise RuntimeError("recording adapter stop")
    monkeypatch.setattr("origin_session.origin_session",lambda:nullcontext(None))
    monkeypatch.setattr("origin_native.create",stop_before_host)
    out=tmp_path/("figures" if embedded else "new.opju")
    result=run_request(q,sources=path,destination=out,allow_host=True)
    assert result["status"]=="failed" and invoked==[(name,HEAD,[list(r) for r in rows])]
    assert not out.exists() and sha256(path.read_bytes()).hexdigest()==before


@pytest.mark.parametrize("clause",["","只用工作表“other”，","不要使用工作表“条件Ⅰ”，",
                                   "使用工作表“条件Ⅰ”，使用工作表“条件I”，","只用工作表“条件Ⅰ”，合并两表，",
                                   "使用工作表“条件Ⅰ”，仅取第 2 行，","使用工作表“条件Ⅰ”，再换算成 mV，"])
def test_unverified_or_extra_instruction_never_selects_active_tab(tmp_path,clause):
    p=source(tmp_path)
    assert "missing" in grouped_raw_request(Q.format(clause),p)
    before=p.read_bytes();out=tmp_path/"new"
    assert run_request(Q.format(clause)+EMBED,sources=p,destination=out,allow_host=True)["status"]=="needs_input"
    assert p.read_bytes()==before and not out.exists()


def test_no_sheet_for_csv_or_implicit_partial_matching(tmp_path):
    csv=tmp_path/"sweep.csv";csv.write_text("t,A,B\n0,1,2\n1,2,3\n")
    assert "sheet" not in grouped_raw_request(Q.format(""),csv)["panel"]
    assert "missing" in grouped_raw_request(Q.format("工作表为“条件Ⅰ”，"),csv)
    p=source(tmp_path)
    assert "missing" in grouped_raw_request(Q.format("只用工作表“条件”，"),p)
    # Quoted scientific titles are data; a worksheet-like string inside them is not a selector.
    assert "missing" in grouped_raw_request(Q.format("").replace("开路电位 (V)","工作表 ‘条件Ⅰ’ (V)"),p)


def test_actual_embedded_group_receipt_cannot_verify_a_different_source_sheet(tmp_path):
    p=source(tmp_path);decl=grouped_raw_request(Q.format("选择工作表“条件Ⅰ”，")+EMBED,p)
    table=decl["table"]
    panel={"kind":"line","group_curves":"require","sheet":"条件Ⅰ","check":{"numbers_sha256":numbers(ROWS)},
           "native_line_group":{"colors":["#123456","#abcdef"],"datasets":["PanelData_B","PanelData_C"]},
           "xy_plots":[{"index":0},{"index":1}]}
    op,graph=MagicMock(),MagicMock();op.find_sheet.return_value.get_labels.return_value=HEAD;op.lt_float.return_value=1
    graph[0].label.return_value.text="\n".join(rf"\l({i}) %({i})" for i in [1,2])
    got=_check_embedded_line_group(op,graph,panel,{"table":table})
    assert got["worksheet"]=="[PanelData]1" and got["source_worksheet"]=="条件Ⅰ"
    # Same labels and values are not themselves proof of the selected source tab.
    for name in (None,"条件I"):
        with pytest.raises(ValueError,match="differs"):
            _check_embedded_line_group(op,graph,dict(panel,sheet=name),{"table":table})
