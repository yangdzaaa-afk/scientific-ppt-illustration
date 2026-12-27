# SPDX-License-Identifier: MIT
"""Original, decoded specimen IDs must survive the report-to-editable-figure boundary."""
import csv
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys

from docx import Document
from openpyxl import load_workbook
from pptx import Presentation
import pytest

SCRIPTS = Path(__file__).resolve().parents[1]/"scripts"
sys.path.insert(0, str(SCRIPTS))
from route_support import xanes_source_table
from scientific_ppt import main


@pytest.mark.parametrize("extension,sep,unit,names,quoted", [
    ("csv", ",", "eV", ["First, foil", "#2, film"], csv.QUOTE_MINIMAL),
    ("tsv", "\t", "keV", ['Fresh "film"', 'Aged "film"'], csv.QUOTE_ALL),
])
def test_one_command_keeps_quoted_ids_in_report_table_chart_and_workbook(tmp_path, capsys, extension, sep, unit, names, quoted):
    paths = [tmp_path/"main.docx", tmp_path/"SI.docx", tmp_path/("edge."+extension)]
    for f in paths[:2]:
        doc = Document();doc.add_paragraph("Synthetic notes: "+f.stem);doc.save(f)
    factor = 1000 if unit == "keV" else 1
    energies = [7205,7204,7203,7202,7201]
    signals = [(.92,.8),(.72,.4),(.5,.7),(.27,.1),(.15,.05)]
    with paths[2].open("w", newline="", encoding="utf8") as f:
        w = csv.writer(f, delimiter=sep, quoting=quoted)
        w.writerow([f"Photon energy ({unit})", *names])
        w.writerows((x/factor, *y) for x,y in zip(energies,signals))
    before = [sha256(p.read_bytes()).hexdigest() for p in paths]
    q = f"只读核查正文和 SI 的交叉引用；分析两条 XANES 谱的半高边位，首列能量单位为 {unit}；将上述结果汇总成单页原生 PPT。"
    out = tmp_path/"new"
    main(["--brief","--execute","--request",q,*[k for p in reversed(paths) for k in ("--source",str(p))],"--output",str(out)])
    status=json.loads(capsys.readouterr().out)
    assert status["status"]=="succeeded" and status["route"]=="word_xanes_briefing"
    assert not status["result"]["metadata"]["host_started"]
    result=json.loads((out/"crossings.json").read_bytes())
    assert result["source_sha256"]==before[2] and result["columns"][1:]==names
    first,next_=result["crossings"]
    assert [first["sample"],next_["sample"]]==names and first["first_up_eV"]==pytest.approx(7203)
    assert [e["direction"] for e in next_["events"]]==["up","down","up"]
    frames=Presentation(out/"briefing.pptx").slides[0].shapes
    t=next(s.table for s in frames if s.name=="Crossings")
    assert [t.cell(i,0).text for i in (1,2)]==names
    chart=next(s.chart for s in frames if s.has_chart)
    assert [s.name for s in chart.series]==names
    for i,ser in enumerate(chart.series):
        assert list(ser.values)==[r[i] for r in signals]
        assert ser._element.xpath("c:xVal/c:numRef/c:f")[0].text=="Sheet1!$A$2:$A$6"
    book=load_workbook(BytesIO(chart.part.chart_workbook.xlsx_part.blob),read_only=True)
    try:
        heading,*data=list(book.active.values)
        assert list(heading)==["Photon energy (eV)",*names]
        for row,x,y in zip(data,energies,signals,strict=True):assert row==pytest.approx((x,*y))
    finally:
        book.close()
    assert before==[sha256(p.read_bytes()).hexdigest() for p in paths]


@pytest.mark.parametrize("header,pattern",[
    ('Energy_eV,"Sample",Sample',"distinct"),
    ('Energy_eV,"Sample ","sample"',"distinct"),
    ('Energy_eV,"Sample, 1","Fe I0 counts, scan 2"',"Detector"),
    ('"Binding energy (eV)","Sample, 1","Sample, 2"',"binding-energy"),
    ('Energy_eV,"no close,detector',"malformed"),
])
def test_decode_before_validating_identity_role_and_structure(tmp_path,header,pattern):
    file=tmp_path/"source.csv"
    file.write_text(header+"\n1,.1,.15\n2,.2,.38\n3,.45,.61\n4,.72,.79\n5,.93,.95\n")
    with pytest.raises(ValueError,match=pattern):
        xanes_source_table(file,question="half_height",sample_count=2)


def test_semicolon_export_with_comment_encoded_header_and_literal_sample_hash(tmp_path):
    file=tmp_path/"export.csv"
    file.write_text('# "Energy (eV)";" #1; Pt";"Pt ""aged"""\n1;.11;.81\n2;.2;.6\n3;.45;.49\n4;.72;.4\n5;.93;.2\n')
    table,scale=xanes_source_table(file,question="half_height",sample_count=2)
    assert table["header"]==["Energy (eV)"," #1; Pt",'Pt "aged"'] and scale==1
    assert table["columns"][0]==[1,2,3,4,5]
