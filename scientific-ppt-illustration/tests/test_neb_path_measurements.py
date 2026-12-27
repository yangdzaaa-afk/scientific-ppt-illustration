# SPDX-License-Identifier: MIT
"""Distinct source columns, sampled barriers and the linked editable Office series must agree."""
import csv
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys
from zipfile import ZipFile

from lxml import etree
from openpyxl import load_workbook
from openpyxl.utils.cell import range_boundaries
from pptx import Presentation
import pytest

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "scripts"))
from scientific_ppt import main
from neb_path_units import bind
from visual_fields import run

Q = "把已完成的 NEB 两条路径能垒曲线整合成可编辑图"
C = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"


def case(tmp, axes=("Path length (Å)", "Relative energy (eV)"), reverse=False):
    paths = []
    # Independent grids/row counts, competing peaks and residual controls;
    # a common, nonzero reference tests conversion BEFORE subtraction.
    for n, xh, yh, xs, ys in [
        ("Bridge", "Length (Å)", "Energy (eV)", [0,.48,1.2,1.4], [-2,-1.7,-1.48,-1.98]),
        ("Hollow", "Path [nm]", "Energy [meV]", [0,.032,.085,.102,.14], [-2000,-1970,-1680,-1740,-1950]),
    ]:
        path = tmp / (n+".csv")
        with path.open("w", newline="") as f:
            w=csv.writer(f);w.writerow(["Image", "Residual (meV)", yh, xh, "QC"])
            w.writerows((i, 700-i*10, y, x, "retained") for i,(x,y) in enumerate(zip(xs, ys)))
        paths.append(dict(name=n,source=path.name,coordinate=xh,energy_eV=yh))
    job=dict(id="measured",mode="neb",reference_eV=-2,axes=list(axes),paths=paths[::-1] if reverse else paths)
    p=tmp/"case.json";p.write_text(json.dumps({"jobs":[job]}))
    return p, job


def cells(ws, ref):
    ref = ref.split("!", 1)[1].replace("$","")
    col,row,col2,row2 = range_boundaries(ref)
    assert col==col2
    return [ws.cell(i,col).value for i in range(row,row2+1)]


@pytest.mark.parametrize("reverse", [False,True])
@pytest.mark.parametrize("xu,xscale,yu,yscale", [("Å",1,"eV",1),("nm",.1,"meV",1000)])
def test_two_real_csvs_to_native_plot_and_workbook(tmp_path,capsys,reverse,xu,xscale,yu,yscale):
    manifest,job=case(tmp_path,("Path length ("+xu+")","Relative energy ("+yu+")"),reverse)
    before={p:sha256(p.read_bytes()).hexdigest() for p in tmp_path.iterdir()}
    out=tmp_path/"bundle"
    main(["--brief","--request",Q,"--source",str(manifest),"--execute","--assemble","--output",str(out)])
    result=json.loads(capsys.readouterr().out)
    assert result["status"]=="succeeded" and all(sha256(p.read_bytes()).hexdigest()==v for p,v in before.items())
    r=json.loads((out/"panels/fields.json").read_bytes())["measured"]["results"]
    wanted={"Bridge":([0,.48,1.2,1.4],[0,.3,.52,.02]),"Hollow":([0,.32,.85,1.02,1.4],[0,.03,.32,.26,.05])}
    curve_names=[p["name"] for p in job["paths"]]
    ppt=out/"figures.pptx"
    chart=Presentation(ppt).slides[0].shapes[0].chart
    assert [s.name for s in chart.series]==curve_names and chart.value_axis.axis_title.text_frame.text.endswith("("+yu+")")
    with ZipFile(ppt) as z:
        root=etree.fromstring(z.read("ppt/charts/chart1.xml"))
        w=load_workbook(BytesIO(z.read(next(n for n in z.namelist() if n.endswith(".xlsx")))),data_only=True)
        for n,series in zip(curve_names,root.findall(".//"+C+"ser"),strict=True):
            x,y=wanted[n];b=r["path_source_bindings"][n]
            assert b["source_sha256"]==before[tmp_path/(n+".csv")] and b["plot_coordinate_unit"]==xu
            assert b["source_columns_1based"]==[4,3] and b["rows"]==len(x)
            peak=r["paths"][n]
            assert peak["sampled_forward_eV"]==pytest.approx(max(y)) and peak["sampled_reverse_eV"]==pytest.approx(max(y)-y[-1])
            assert peak["sampled_peaks"][0]["coordinate"]==pytest.approx([x[2]*xscale]*2)
            for kind,array,scale in [("xVal",x,xscale),("yVal",y,yscale)]:
                ref=series.find(C+kind+"/"+C+"numRef")
                assert cells(w.active,ref.findtext(C+"f"))==pytest.approx([v*scale for v in array])
                assert [float(e.text) for e in ref.findall(C+"numCache/"+C+"pt/"+C+"v")]==pytest.approx([v*scale for v in array])
        w.close()


@pytest.mark.parametrize("xh,yh,axes",[
    ("Image","Energy (eV)",["Distance (Å)","E"]), ("Image","Energy",["Distance","Energy"]),
    ("Distance (Å)","Energy (eV)",["Image","E"]), ("Normalized coordinate","E",["Distance (nm)","E"]),
    ("Reaction coordinate","Force (eV/Å)",["x","E"]), ("d","Energy [eV/atom]",["x","E"]),
    ("d","E (kJ/mol)",["x","E"]), ("d","Energy (MeV)",["x","E"]),("d","Energy MEV",["x","E"]), ("d","Energy / hartree",["x","E"]),
    ("d","Energy (eV) [meV]",["x","E"]), ("d","Residual (meV)",["x","E"]),("d","Energy_SD (eV)",["x","E"]),
    ("Energy (eV)","E",["x","E"]), ("Distance (nm)","E",["Distance (ps)","E"]),
    ("d","E",["x","Relative force (eV/Å)"]),("d","eV",["x","Calibrated (mV)"]),
])
def test_contradictory_unsupported_and_nonenergy_channels(xh,yh,axes):
    with pytest.raises(ValueError):bind(xh,yh,axes)


@pytest.mark.parametrize("yh,expected", [("Energy_meV",.001),("Energy / eV",1),("Image energy (meV)",.001),("Energy(sigma->0) (eV)",1),("E",1)])
def test_declared_and_explicit_energy(yh,expected):
    b=bind("d",yh,["Distance (Å)","Energy"])
    assert b["energy_to_eV"]==expected and b["coordinate_unit"] is None


def test_no_output_for_bad_single_path_label_or_duplicate_selector(tmp_path):
    spec,job=case(tmp_path)
    for name in ["Residual (meV)","Path [nm]"]:
        job["paths"][1]["energy_eV"]=name
        spec.write_text(json.dumps({"jobs":[job]}))
        with pytest.raises(ValueError):run(spec,tmp_path/"result")
        assert not (tmp_path/"result").exists()


@pytest.mark.parametrize("energy",["eV", "meV"])
def test_first_point_reference_is_converted_before_subtraction(tmp_path, energy):
    path=tmp_path/"raw.csv"; factor=1 if energy=="eV" else 1000
    path.write_text("Image,Energy ["+energy+"]\n"+"".join(f"{i},{v*factor}\n" for i,v in enumerate([-5,-4.5,-4.9])))
    job=dict(id="single",mode="neb",source=path.name,coordinate="Image",energy_eV="Energy ["+energy+"]")
    manifest=tmp_path/"job.json";manifest.write_text(json.dumps({"jobs":[job]}))
    run(manifest,tmp_path/"good")
    data=json.loads((tmp_path/"good/fields.json").read_bytes())["single"]["results"]
    assert data["reference_eV"]==-5 and data["sampled_forward_eV"]==.5
    assert data["path_source_bindings"]["NEB"]["plot_coordinate_unit"]=="image_index"


@pytest.mark.parametrize("table", ["Image,E,E\n0,2,1\n1,3,4\n2,4,1\n","Image,E\n0,0\n1,nan\n2,1\n",
                                    "Image,E\n0,0\n1,0.1,0.2\n2,0\n"])
def test_ambiguous_ragged_or_nonfinite_is_not_a_valid_measurement(tmp_path,table):
    (tmp_path/"raw.csv").write_text(table)
    cfg=tmp_path/"j.json";cfg.write_text(json.dumps({"jobs":[dict(id="a",mode="neb",source="raw.csv",coordinate="Image",energy_eV="E")]}))
    with pytest.raises(ValueError):run(cfg,tmp_path/"new")
    assert not (tmp_path/"new").exists()
