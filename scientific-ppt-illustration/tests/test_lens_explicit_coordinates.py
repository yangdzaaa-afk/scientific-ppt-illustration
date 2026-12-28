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

@pytest.mark.parametrize("source_unit", ["eV","keV"])
@pytest.mark.parametrize("request_unit", ["eV","keV"])
@pytest.mark.parametrize("reverse", [False,True])
def test_decimal_unit_equivalence_preserves_only_measured_endpoints(tmp_path,monkeypatch,source_unit,request_unit,reverse):
    from decimal import Decimal
    from route_support import spectral_csv
    # The first/last points are just outside the interval, not measurement noise.
    kev_x = list(map(Decimal,["8.100999999999998","8.101","8.120","8.139","8.139000000000002"]))
    y = [-1e6,1000,4,-30,1e6]
    if reverse: kev_x.reverse();y.reverse()
    source=tmp_path/("raw.tsv" if reverse else "raw.csv")
    with source.open("w",newline="") as stream:
        w=csv.writer(stream,delimiter="\t" if reverse else ","); w.writerow(["Energy_"+source_unit,"s"])
        w.writerows(zip([str(v * (1000 if source_unit=="eV" else 1)) for v in kev_x],y,strict=True))
    interval="8101 至 8139 eV" if request_unit=="eV" else "8.101 至 8.139 keV"
    args,missing=payload(tmp_path,source,"把 XANES 在 "+interval+" 放大，保留 Origin 原生联动。")
    assert missing==["allow_host"] and args["region"]==[8101.,8139.,-91.8,1061.8]
    seen={}
    def prebuild(csv_path,*a,**kw):
        header,columns=lens.read_xy(csv_path)
        seen.update(header=header,x=list(columns[0]),y=list(columns[1]))
        return {}
    monkeypatch.setattr(lens,"build",prebuild)
    csv_path,cleanup=spectral_csv(source)
    try:
        lens.magnify_from_data(csv_path,tmp_path/"no.opju",region=args["region"])
    finally:
        if cleanup: cleanup.cleanup()
    assert seen["header"]==["Energy_eV","s"] and seen["x"]==[float(v*1000) for v in kev_x]
    assert seen["y"]==y and not (tmp_path/"no.opju").exists()


def test_preserve_source_decimal_digits_through_tsv_planning_and_prebuild(tmp_path,monkeypatch):
    from route_support import spectral_csv
    # Scaling the shortest spelling of an already-rounded source float would
    # put this measured endpoint one stored eV double outside the interval.
    src=tmp_path/"fine.tsv"
    src.write_text("Energy_keV\tS\n9.875\t0\n9.876\t2\n9.877\t1\n9.8779924013951756\t1000\n9.879\t3\n")
    a,missing=payload(tmp_path,src,"把 XANES 在 9.876 至 9.8779924013951756 keV 放大，保留 Origin 原生联动。")
    assert missing==["allow_host"] and a["region"][:2]==[9876.,9877.992401395175]
    assert a["region"][3]>1000 and a["region"][3]<1061
    seen={}
    def inspect_csv(csv_path,*args,**kw):
        seen["xs"]=list(lens.read_xy(csv_path)[1][0]);return {}
    monkeypatch.setattr(lens,"build",inspect_csv)
    csv_path,cleanup=spectral_csv(src)
    try: lens.magnify_from_data(csv_path,tmp_path/"no.opju",region=a["region"])
    finally: cleanup.cleanup()
    assert seen["xs"]==[9875.,9876.,9877.,9877.992401395175,9879.]


@pytest.mark.parametrize("token",["nan","-inf","not_numeric"])
def test_malformed_kev_still_refused(tmp_path,token):
    src=data(tmp_path/"invalid.csv",[8.,8.1,token,8.3,8.4],[[0.,5.,3.,7.,1.]],"Energy_keV")
    state=run_request("把 XANES 在 8.1 至 8.3 keV 放大，保留 Origin 原生联动。",sources=[src],destination=tmp_path/"no.opju")
    issue=state["action_registry"]["missing_parameters"]["route_1_origin_lens"]
    assert state["status"]=="needs_input" and len(issue)==1 and "第 4 行第 1 列" in issue[0] and "不是有限数值" in issue[0]
    assert not (tmp_path/"no.opju").exists()
    with pytest.raises(ValueError):
        lens.magnify_from_data(src,tmp_path/"no.opju",region=[8100.,8300.,0.,9.])
