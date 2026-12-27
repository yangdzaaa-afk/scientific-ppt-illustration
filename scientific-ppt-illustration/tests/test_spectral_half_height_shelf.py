# SPDX-License-Identifier: MIT
"""Report what the measured piecewise-linear flanks establish, not an arbitrary width."""
from pathlib import Path
import sys

import numpy as np
import pytest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"scripts"))
from origin_analysis import derive


def measured(x,y,*,direction=1,sign=1,endpoints=False,window=None):
    x=np.array(x,dtype=float);y=np.array(y,dtype=float)
    blank=16+(x-x[0])/8
    data=np.column_stack((x,blank+sign*y,blank))[::direction]
    j=dict(mode="spectral_metrics",axes=["Wavenumber (cm⁻¹)","Detector"],x="q",y="det",
           baseline="endpoints" if endpoints else "column",bands=[dict(name="band",range=window or [x[0],x[-1]],
           polarity="positive" if sign==1 else "negative")],sigma=.25)
    if not endpoints:j["baseline_column"]="blank"
    graphs,report=derive(j,["q","det","blank"],data)
    np.testing.assert_array_equal(graphs[0][2],data[:,:2])
    return report["bands"]["band"]


@pytest.mark.parametrize("direction",[1,-1])
@pytest.mark.parametrize("sign",[1,-1])
@pytest.mark.parametrize("endpoints",[False,True])
def test_two_plateaus_do_not_determine_a_point(direction,sign,endpoints):
    x=[100,101,102,103,104,106,108,109,112,114,115]
    y=[0,2,4,4,7,8,7,4,4,2,0]
    m=measured(x,y,direction=direction,sign=sign,endpoints=endpoints)
    assert m["position_status"]=="resolved" and m["maximum_position"]==106
    assert m["fwhm"] is None and m["fwhm_status"]=="half_height_plateau"
    assert m["half_height_contacts"]=={"left":[102,103],"right":[109,112]}
    assert m["fwhm_range"]==[6,10] and m["area_se"]>0


def test_one_plateau_and_interpolation_on_opposite_flank():
    m=measured([0,1,2.5,4,7,9,11.5,14,16],[0,2,5,5,10,8,6,2,0],direction=-1,sign=-1)
    assert m["half_height_contacts"]=={"left":[2.5,4],"right":[12.125,12.125]}
    assert m["fwhm_range"]==[8.125,9.625] and m["fwhm"] is None


@pytest.mark.parametrize("touch,win",[(False,[2,10]),(True,None)])
def test_no_unbounded_or_non_crossing_width_assertion(touch,win):
    m=measured(range(11),[0,5 if touch else 1,4,4,7,8,6,4,4,2,0],window=win)
    assert m["fwhm_status"]=="unbracketed_half_height_plateau" and m["fwhm"] is None
    assert m["half_height_contacts"]=={"left":[2,3],"right":[7,8]} and "fwhm_range" not in m


def test_exact_isolated_and_merely_near_half_remain_scalar():
    for y in ([0,2,3,4,7,8,7,4,3,2,0],[0,2,4-1e-8,4,7,8,7,4,4-1e-8,2,0]):
        m=measured(range(11),y)
        assert m["fwhm_status"]=="measured" and m["fwhm"]==4
        assert "fwhm_range" not in m and "half_height_contacts" not in m
