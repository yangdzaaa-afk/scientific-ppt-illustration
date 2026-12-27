# SPDX-License-Identifier: MIT
"""Only a measured 2θ axis in degrees and a compatible acquisition can support candidate labels."""
from pathlib import Path
import sys
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from route_support import _candidate_scan_conditions, xrd_chart_source_table
from scientific_ppt import plan_request
from xrd_pipeline import run

PPT = "从 XRD 原始数据自动寻峰，按内置参考卡片标注候选晶面，候选物相为 Al、Fe，使用 Cu Kα1，做成可编辑 PPT。"
OPJU = PPT.replace("做成可编辑 PPT", "生成 Origin 工程")


@pytest.mark.parametrize("x,y,rad", [
    ("2θ (°)","Observed counts [acquisition wavelength=0.154056 nm]","CuKa1"),
    ("2-theta [degrees] [λ=1.78896 Å]","Observed intensity", "CoKa1"),
    ("tth_deg","Observed counts [入射辐射=Cu Kα 双线]","CuKa-doublet"),
    ("two_theta/°","Counts [sample=Co Kα1]",1.54056),
    ("两倍衍射角 (度)","Observed counts (not a fitted profile)", "MoKa2"),
    ("two theta (deg)","Observed counts (detector 2, wavelength=0.070930 nm)", "MoKa1"),
])
def test_explicit_acquisition_and_unrelated_sample_names(x, y, rad):
    _candidate_scan_conditions([x,y],rad)


@pytest.mark.parametrize("x,y,rad,why", [
    ("Angle (deg)","Counts","CuKa1","explicit 2θ"),
    ("X (deg)","Counts","CoKa1","explicit 2θ"),
    ("2θ","Counts",1.54056,"explicit 2θ"),
    ("theta (deg)","Counts","CuKa1","explicit 2θ"),
    ("2θ (rad)","Counts","CuKa1","explicit 2θ"),
    ("-2θ (deg)","Counts","CuKa1","explicit 2θ"),
    ("2/θ (deg)","Counts","CuKa1","explicit 2θ"),
    ("2θ (deg) [λ=1.78896 Å]","Counts","CuKa1","disagrees"),
    ("2θ (°)","Observed counts [波长=0.154056 nm]","CoKa1","disagrees"),
    ("tth_deg","Observed counts [radiation=Cu Kα doublet]","CuKa1","disagrees"),
    ("2theta_deg","Observed counts [incident wavelength=0.154056]","CuKa1","Clarify"),
    ("2theta_deg","Counts [incident radiation=unknown]","CuKa1","Clarify"),
    ("2theta_deg","Counts [wavelength=1.54056 Å, 1.78896 Å]","CuKa1","Clarify"),
    ("2theta_deg","Counts [wavelength=1.54056 Å; λ=1.78896 Å]","CuKa1","disagrees"),
    ("2theta_deg","Ycalc (counts) [wavelength=1.54056 Å]","CuKa1","model/fit/residual"),
])
def test_candidate_geometry_ambiguity_and_conflicting_radiation(x, y, rad, why):
    with pytest.raises(ValueError, match=why):
        _candidate_scan_conditions([x,y],rad)


@pytest.mark.parametrize("name,why", [("2θ (°),Counts [incident wavelength=1.78896 Å]", "disagrees"),
                                      ("Angle (deg),Counts", "explicit 2θ")])
def test_declared_cards_block_ppt_and_origin_before_native_writer(tmp_path,name,why):
    p=tmp_path/"untouched.csv";p.write_text(name+"\n20,1\n21,2\n22,1\n23,2\n24,1\n")
    original=p.read_bytes()
    for query in [PPT,OPJU]:
        binding=plan_request(query,sources=[p])["source_binding"]
        assert why in str(binding.get("input_issue") or binding["missing_inputs"])
    with pytest.raises(ValueError,match=why):
        xrd_chart_source_table(p,radiation="CuKa1")
    with pytest.raises(ValueError,match=why):
        run(p,tmp_path/"s.opju",phases=["COD-4004108","COD-9006588"],radiation="CuKa1",candidate_only=True)
    assert not (tmp_path/"s.opju").exists() and original==p.read_bytes()
