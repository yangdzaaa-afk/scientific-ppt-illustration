# SPDX-License-Identifier: MIT
"""Independent controls: input provenance, distinct reflections, reference vs sample, safe output."""
from pathlib import Path
import sys

import numpy as np
import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))
sys.path.insert(0, str(HERE))

import origin_lens
import origin_spectra
import xrd_pipeline
from route_support import raw_spectra_plan
from scientific_ppt import run_request
from test_natural_rawdata_e2e import ag_xanes_curve, fake_lens_build, fake_xrd_origin
from test_xrd_overlap import DATASET, install_fake_origin, scan
from xrd_library import reference_peaks

XRD = "给这个 XRD 标注晶面并画参考棒图，样品是 Ag"
XANES = "放大 Ag K-edge XANES 近边，突出样品之间的差异，以 Ag foil 为参考，保留 Origin 联动。"


def table(path, header, *columns):
    np.savetxt(path, np.column_stack(columns), fmt="%.8f", header=",".join(header), comments="", delimiter=",")
    return path


def split_peaks(tmp_path, header="2theta_degree"):
    x = np.arange(30, 90, .005)
    y = 10 + .005 * np.random.default_rng(51).normal(size=len(x))
    for angle, height in [(37.97, 55), (38.1464, 100), (38.32, 60)]:
        y += height * np.exp(-.5*((x-angle)/.025)**2)
    return table(tmp_path/"raw.csv", [header, "counts"], x, y), x, y


def test_xrd_uses_scan_range_and_does_not_count_one_family_three_times(tmp_path):
    _, x, y = split_peaks(tmp_path)
    r = origin_spectra.identify_scan(x, y, {"composition":"Ag"})
    assert r["span"] == pytest.approx([min(x), max(x)])
    c = r["candidates"][0]
    assert c["matched_count"] == 3
    assert c["independent_non_substrate_reflections"] == 1
    assert not r["assessment"]["supported"]
    assert any(row["hkl"] == "(220)" for row in c["missing_strong"])


def test_explicit_wavelength_and_incompatible_quantities(tmp_path, monkeypatch):
    raw, x, y = split_peaks(tmp_path)
    original = raw.read_bytes()
    for i, hint in enumerate(("波长 0.178896 nm", "λ=1.78896 Å", "使用 Co Kα1")):
        seen = {}
        fake_xrd_origin(monkeypatch, seen)
        run = run_request(XRD+"，"+hint, sources=[raw], destination=tmp_path/f"run{i}.opju", allow_host=True)
        assert run["status"] == "succeeded"
        rad = seen["edit"]["radiation"]
        result = reference_peaks({"phases":["Ag"], "radiation":rad})
        angle = next(p["angle"] for p in result["references"] if p["hkl"] == "(111)")
        assert angle == pytest.approx(44.5621, abs=.0001)
    assert raw.read_bytes() == original
    for hint in ("λ=0.0 Å", "λ=1.78896", "Cu Kα1，λ=1.78896 Å"):
        with pytest.raises(ValueError):
            raw_spectra_plan(XRD+"，"+hint, [raw], "origin_spectra")
    for header in ("Q_nm^-1", "d (Å)", "2theta (rad)", "theta_degree"):
        table(raw, [header, "counts"], x,y)
        with pytest.raises(ValueError,match="2θ"):
            raw_spectra_plan(XRD, [raw], "origin_spectra")


def test_reference_roles_invariant_to_units_order_and_file_layout(tmp_path, monkeypatch):
    x, a = ag_xanes_curve(noise=0)
    _, b = ag_xanes_curve(shift=.25,noise=0)
    _, foil = ag_xanes_curve(shift=6,noise=0)
    foilfile = table(tmp_path/"foil.csv", ["Energy_keV", "Ag foil"], x/1000,foil)
    cases = [
        (["Ag", "Sample B", "Ag foil"], [a,b,foil], False, 1.0),
        (["Ag foil", "Ag", "Sample B"], [foil,a,b], False, 1000.0),
        (["Ag", "Sample B"], [a,b], True, 1000.0),
    ]
    windows = []
    for i,(headers,curves,separate,scale) in enumerate(cases):
        raw = table(tmp_path/f"src{i}.csv", ["Energy_keV" if scale==1000 else "Energy_eV",*headers], x/scale,*curves)
        original = raw.read_bytes()
        sources = [raw,foilfile] if separate else [raw]
        seen = {}
        monkeypatch.setattr(origin_lens,"build",fake_lens_build(seen))
        state = run_request(XANES,sources=sources,destination=tmp_path/f"lens{i}.opju",allow_host=True)
        assert state["status"] == "succeeded"
        report = state["artifacts"]["result_1"]["metadata"]["report"]
        mapping = report["mapping"]
        if separate:
            from hashlib import sha256
            assert mapping["reference_data"] == str(foilfile.resolve())
            assert mapping["reference_sha256"] == sha256(foilfile.read_bytes()).hexdigest()
        assert mapping["reference_series"] == mapping["edge_shift_reference"] == "Ag foil"
        assert report["sample_names"] == ["Ag","Sample B"]
        assert set(mapping["driving_pair"]) == {"Ag", "Sample B"}
        assert mapping["edge_shift_vs_reference"] == pytest.approx({"Ag":-6, "Sample B":-5.75},abs=.03)
        assert seen["header"][0] == "Energy_eV"
        assert raw.read_bytes() == original
        windows.append(mapping["difference_region"])
    assert windows[1] == pytest.approx(windows[0])
    assert windows[2] == pytest.approx(windows[0])
    for headers in (["Ag","Au foil"], ["Ag foil","Ag foil"]):
        raw = table(tmp_path/"wrong.csv", ["Energy_eV",*headers],x,a,foil)
        with pytest.raises(ValueError, match="参考列"):
            raw_spectra_plan(XANES,[raw],"origin_lens")


def test_no_co_label_reaches_screening_and_label_matching(tmp_path, monkeypatch):
    x,y = scan(77.45, phases=("Ag","Ti"), noise=0)
    raw = table(tmp_path/"source.csv", ["2theta","counts"], x,y)
    install_fake_origin(monkeypatch,tmp_path,x,y)
    monkeypatch.setattr("origin_figures.build",lambda spec,out:Path(out).write_bytes(b"host stub"))
    monkeypatch.setattr(xrd_pipeline,"_single_graph_name",lambda _: "Graph1")
    monkeypatch.setattr(xrd_pipeline,"_first_dataset",lambda _: DATASET)
    seen = {}
    identify = origin_spectra.identify_scan
    def observe(x,y,spec,base):
        seen.update(spec)
        return identify(x,y,spec,base)
    monkeypatch.setattr(origin_spectra,"identify_scan",observe)
    rep = xrd_pipeline.run(raw,tmp_path/"out.opju",phases=["Ag","Ti"],co_label=False,resolve=.05,sticks=False)
    assert seen["co_label"] is False and seen["resolve"] == .05
    assert not rep["composite_labels"] and "Ag (200)" in rep["labels_added"]


def test_scientific_cli_output_never_clobbers_inputs_or_existing_reports(tmp_path):
    src = table(tmp_path/"source.csv", ["Energy_eV","counts"], np.arange(20),np.arange(20))
    sentinel = tmp_path/"report.json"
    sentinel.write_text("user data")
    original = src.read_bytes()
    for dest in (src,sentinel):
        with pytest.raises((FileExistsError,ValueError)):
            origin_spectra.main(["xanes",str(src),"--output",str(dest)])
        with pytest.raises((FileExistsError,ValueError)):
            xrd_pipeline.main([str(src),str(tmp_path/"out.opju"),"--report",str(dest)])
    assert src.read_bytes() == original and sentinel.read_text() == "user data"
    with pytest.raises(ValueError,match="OPJU"):
        xrd_pipeline._read_scan(tmp_path/"project.opju")


def test_exafs_axis_units_and_reciprocal_notation():
    ck = origin_spectra.check_exafs_label
    with pytest.raises(ValueError, match="R-space"):
        ck("magnitude",2,"FT k²χ(R) (a.u.)","k (Å⁻¹)")
    with pytest.raises(ValueError, match="needs unit"):
        ck("chi",1,"kχ(k) (1/Å²)","k (Å⁻¹)")
    ck("chi",2,"k²χ(k) (1/Å²)","k (Å⁻¹)")
