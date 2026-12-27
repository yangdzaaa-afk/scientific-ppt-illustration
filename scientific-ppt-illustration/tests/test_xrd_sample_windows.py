# SPDX-License-Identifier: MIT
"""Real acquisition domains, not min/max span or arrays inferred from a drawing."""
import csv,json,math,sys
from pathlib import Path
import numpy as np
from pptx import Presentation
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from scientific_ppt import run_request
from route_support import xrd_chart_source_table,xrd_peak_figure_parameters
from xrd_windows import spans,checked_intervals,ambiguous_jump

Q='从 XRD 数据自动寻峰，标注晶面，做成可编辑 PPT，候选物相为 Fe，使用 Cu Kα1。'
def make(path,rev=False):
    # bcc Fe: omit (200) scan altogether, include a genuinely blank window on (220).
    ang=lambda s:math.degrees(2*math.asin(1.54056*math.sqrt(s)/(2*2.8665)))
    data=[]
    for i,(s,n) in enumerate(((2,131),(6,167),(8,143),(10,153)),1):
        v=ang(s);x=np.linspace(v-.9,v+.9,n)
        y=(15+np.sin(np.arange(n)*1.3)*.05)+((100/i)*np.exp(-.5*((x-v)/.055)**2) if s!=8 else 0)
        data.extend(zip(x.round(6),y.round(4),[i]*n))
    if rev:data.reverse()
    with path.open('w',newline='') as f:w=csv.writer(f);w.writerow(['2theta_deg','Measured counts','scan_window']);w.writerows(data)
    return data

@pytest.mark.parametrize('rev',[True,False])
def test_measured_windows_are_not_missing_lines_and_stay_native(tmp_path,rev):
    f=tmp_path/'Fe.csv';raw=make(f,rev);out=tmp_path/'native';r=run_request(Q,sources=[f],destination=out)
    assert r['status']=='succeeded',r.get('nodes')
    a=json.loads((out/'xrd-report.json').read_text());c=a['screening']['candidates'][0]
    assert len(a['acquired_windows'])==4 and a['source_rows']==len(raw)
    assert '(200)' not in [m['hkl'] for m in c['missing_strong']+c['matched']]
    assert '(220)' in [m['hkl'] for m in c['missing_strong']]
    assert all(m['hkl'] in m['hkl_families'] for m in c['matched'])
    assert a['screening']['assessment']['confirmation']=='none'
    chart=next(s.chart for s in Presentation(out/'figure.pptx').slides[0].shapes if s.has_chart)
    assert len(chart.series)==4 and not chart.has_legend
    for orig,series in zip(a['acquired_windows'],chart.series,strict=True):
        start,end=orig['source_rows_1based'];expected=raw[start-1:end]
        x=np.asarray(series._element.xpath('c:xVal/c:numRef/c:numCache/c:pt/c:v/text()'),dtype=float)
        np.testing.assert_allclose(x,[row[0] for row in expected],rtol=1e-14)
        np.testing.assert_allclose(series.values,[row[1] for row in expected],rtol=1e-14)
    # Exact labels each reference a local data index; global rows still index immutable source observations.
    for label in a['labels']:
        i=label['data_index'];assert raw[i][2]==label['scan_window'] and raw[i][0]==label['source_angle_deg']
        assert label['text'] in chart.series[label['series_index']]._element.xml

def test_unflagged_gap_asks_never_infers_and_single_window_can_be_explicit(tmp_path):
    p=tmp_path/'Fe.csv';data=make(p);x=[v[0] for v in data];assert ambiguous_jump(x) and ambiguous_jump(x[::-1])
    with p.open('w') as f:w=csv.writer(f);w.writerow(['2theta_deg','Counts']);w.writerows([row[:2] for row in data])
    with pytest.raises(ValueError,match='no gaps inferred'):xrd_chart_source_table(p,allow_windows=True)
    assert len(spans(x,[1]*len(x)))==1
    assert not ambiguous_jump([1,2,3,4,8,9,11,14,15,16,19])

@pytest.mark.parametrize('ids',[[1]*7+[2]*7+[1]*7,[1]*4+[2]*17,[1.01]*21,[0]*21])
def test_explicit_codes_refuse_ambiguous_windows(ids):
    with pytest.raises(ValueError):spans(list(range(1,len(ids)+1)),ids)

def test_decimal_window_identity_does_not_round_to_integer(tmp_path):
    p=tmp_path/'x.csv';p.write_text('2theta_deg,Counts,scan_window\n'+''.join(f'{10+i},1,1.000000000000000001\n' for i in range(7)))
    with pytest.raises(ValueError,match='literal positive integer'):xrd_chart_source_table(p,allow_windows=True)
    with pytest.raises(ValueError):xrd_chart_source_table(p,native=True)

@pytest.mark.parametrize('bad',[[],[[0,1]],[[30,35],[32,39]],[[35,38],[25,27]]])
def test_never_accept_invalid_coverage_intervals(bad):
    with pytest.raises(ValueError):checked_intervals(bad)

def test_limited_conversational_creation_and_explicit_single_component():
    s='用这份 XRD 扫描做一张可编辑的 PPT 曲线图。候选物相为 Ni，使用 Cu Kα1 单线，自动寻峰并标注晶面。'
    assert xrd_peak_figure_parameters(s)['radiation']=='CuKa1'
    assert 'missing' in xrd_peak_figure_parameters(s.replace('Cu Kα1','Cu Kα'))
    assert 'missing' in xrd_peak_figure_parameters(s+'同时拟合晶粒尺寸。')

@pytest.mark.parametrize("case",["window","continuous","trimmed-edge","resolved-reverse","narrow-single"])
def test_distinct_same_phase_families_within_one_observed_width_are_not_unique(case):
    """Synthetic signals at real anhydrite card positions, not a fitted specimen."""
    from origin_spectra import identify_scan
    from xrd_library import load,reflections
    ident="COD-9017811"
    phase=next(p for p in load() if p["id"]==ident)
    lines=reflections(phase,{"radiation":"CuKa1","range":[18,58]})
    centers=[25.437,31.3556,38.6378,40.8083,48.6781,55.7202]
    narrow=case in {"resolved-reverse","narrow-single"}
    slices=[np.linspace(c-.6,c+.6,1201 if narrow else 121) for c in centers]
    if case=="continuous":slices=[np.linspace(24.8,56.4,3161)]
    if case=="trimmed-edge":slices[0]=np.linspace(24.83,25.56,74)
    x,y,ids=[],[],[]
    for k,t in enumerate(slices,1):
        signal=40+.035*np.sin(np.arange(len(t))*1.2)
        for ref in lines:
            if case=="narrow-single" and 25.43<ref["angle"]<25.46:continue
            if t[0]-1 < ref["angle"] < t[-1]+1:
                signal+=ref["intensity"]*np.exp(-.5*((t-ref["angle"])/(.003 if narrow else .045))**2)
        x.extend(t.round(6));y.extend(signal.round(4));ids.extend([k]*len(t))
    if case=="resolved-reverse":x.reverse();y.reverse();ids.reverse()
    spec={"phases":[ident],"radiation":"CuKa1","tolerance":.12,"smoothing":False if narrow else "auto"}
    out=identify_scan(x,y,spec,scan_windows=None if case=="continuous" else spans(x,ids))
    result=out["candidates"][0]
    selected=[m for m in result["matched"] if 25.3<m["observed"]<25.55]
    missing={m["hkl"] for m in result["missing_strong"] if 25.3<m["angle"]<25.55}
    assert out["assessment"]["confirmation"]=="none"
    if case=="resolved-reverse":
        assert [m["hkl"] for m in selected]==["(200)","(020)"] and not missing
    elif case=="narrow-single":
        assert [m["hkl"] for m in selected]==["(200)"] and missing=={"(020)"}
    else:
        m,=selected
        assert m["hkl"] is None and set(m["hkl_families"])=={"(200)","(020)"} and not missing
        assert len({r["d"] for r in m["possible_references"]})==2
        lo,hi=m["measured_half_height_deg"]
        assert all(lo<r["angle"]<hi and abs(m["observed"]-r["angle"])<=.12 for r in m["possible_references"])
        if case=="trimmed-edge":
            # The second reference lies beyond the assessable upper edge (.12° guard)
            # but still within the measured feature; it is neither scored nor asserted present.
            assert max(r["angle"] for r in m["possible_references"])>out["peak_finding"]["coverage_windows_deg"][0][1]
