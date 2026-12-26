# SPDX-License-Identifier: MIT
"""Native sampling coordinates are measurements, not rounded display strings."""
import csv
from hashlib import sha256
from math import isclose,isfinite,nextafter,inf
from pathlib import Path
import sys

import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import origin_lens as lens
from route_support import _sampled_lens_region, ExplicitLensWindowError
from scientific_ppt import run_request

def data(p,x,y,header="Energy_eV"):
    with p.open("w",newline="")as f:
        w=csv.writer(f);w.writerow([header,*[f"S{i}" for i in range(len(y))]])
        w.writerows(zip(x,*y,strict=True))
    return p
def payload(tmp,src,request):
    digest=sha256(src.read_bytes()).hexdigest();out=tmp/"candidate.opju"
    s=run_request(request,sources=[src],destination=out)
    assert s["status"]=="needs_input" and not out.exists() and sha256(src.read_bytes()).hexdigest()==digest
    return s["nodes"][2]["metadata"]["execution"],next(iter(s["action_registry"]["missing_parameters"].values()))

@pytest.mark.parametrize("reverse,unit",[(False,1),(False,1e-9),(True,1e-9),(True,-1e-12)])
def test_actual_unified_plan_and_native_prebuild_geometry(tmp_path,monkeypatch,reverse,unit):
    x=[8990,8990.5,8991,8991.5,8992,8992.5];y=[v*unit for v in (1,2,3,7,8,9)];z=[v*unit for v in (2,3,5,8,9,12)]
    src=data(tmp_path/'raw.csv',x[::-1] if reverse else x,[v[::-1] if reverse else v for v in (y,z)])
    args,missing=payload(tmp_path,src,"把 XANES 在 8990.5 至 8992 eV 放大，保留 Origin 原生联动。")
    region=args['region'];assert missing==['allow_host'] and region[:2]==[8990.5,8992]
    wanted=sorted([1.58*unit,9.42*unit]);assert all(isclose(a,b,rel_tol=2e-15,abs_tol=0) for a,b in zip(region[2:],wanted))
    class AtHostBoundary(Exception):pass
    seen={}
    def stop(source,output,region,window,**kwargs):
        seen.update(region=list(region),window=window);raise AtHostBoundary
    monkeypatch.setattr(lens,'build',stop)
    with pytest.raises(AtHostBoundary):
        lens.magnify_from_data(src,tmp_path/'not-created.opju',technique="XANES",region=region)
    assert seen['region']==region and all(isfinite(v) for v in seen['window']) and not (tmp_path/'not-created.opju').exists()

def test_fine_requested_abscissae_survive_and_native_geometry_can_use_them(tmp_path):
    xs=[4000+i*1e-5 for i in range(6)]
    src=data(tmp_path/'fine.csv',xs,[[1,2,3,7,8,9]])
    a,missing=payload(tmp_path,src,"把 XANES 在 4000.000010 至 4000.000040 eV 放大，保留 Origin 原生联动。")
    assert missing==['allow_host'] and a['region'][:2]==[4000.00001,4000.00004]
    assert len(lens.window_for_region(a['region'],xlim=[xs[0],xs[-1]],ylim=[1,9]))==3

@pytest.mark.parametrize("count",[1,2,8])
def test_multiple_channels_at_one_energy_do_not_supply_a_second_coordinate(tmp_path,count):
    src=data(tmp_path/'raw.csv',[1,2,3,4,5],[[float(j+i) for i in range(5)] for j in range(count)])
    a,missing=payload(tmp_path,src,"把 XANES 在 2.9 至 3.1 eV 放大，保留 Origin 原生联动。")
    assert '不同的实测横坐标' in missing[0] and not a.get('region')
    # Repeated measurements at exactly the same coordinate also cannot certify a span.
    with pytest.raises(ExplicitLensWindowError):_sampled_lens_region([1.,2.,2.,4.,5.],[[1.,2.,3.,4.,5.]],1.9,2.1)

def test_local_flat_zero_uses_selected_data_scale_and_all_flat_denies_automatic_placement():
    x=[0.,1.,2.,3.,4.]
    for scale in [1.,1e-9,1e8]:
        a=_sampled_lens_region(x,[[-2*scale,0.,0.,0.,8*scale]],1.,3.)
        assert a[2:]==pytest.approx([-.5*scale,.5*scale],rel=2e-15,abs=0)
        b=_sampled_lens_region(x,[[scale,3*scale,3*scale,3*scale,8*scale]],1.,3.)
        assert b[2:]==pytest.approx([2.85*scale,3.15*scale],rel=2e-15,abs=0)
    with pytest.raises(ExplicitLensWindowError,match='纵轴无跨度'):_sampled_lens_region(x,[[1e-9]*5],1.,3.)

def test_outward_padding_cannot_publish_nonfinite_geometry():
    with pytest.raises(ExplicitLensWindowError):
        _sampled_lens_region([0.,1.,2.],[[0.,1e308,nextafter(inf,0)]],1.,2.)
