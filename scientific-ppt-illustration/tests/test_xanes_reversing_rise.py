# SPDX-License-Identifier: MIT
"""Check operational energy definitions on unrelated spectra, without assigning valence."""
import csv,hashlib,sys
from pathlib import Path
import numpy as np
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from origin_spectra import analyze_xanes,xanes_zoom,xanes_zoom_multi,raw_xanes_report,XanesUnsupportedEdge

x=np.arange(7040.,7170.01,.1)
step=lambda t:1/(1+np.exp(-(x-t)/1.6))
spike=lambda t:.34*np.exp(-.5*((x-t)/.45)**2)
a=.08+step(7112)+spike(7098)
b=.08+step(7112)+spike(7102)

@pytest.mark.parametrize('rev',[False,True])
def test_reversing_narrow_feature_retains_its_numeric_definition_and_recommends_both_regions(rev):
    r=xanes_zoom(x[::-1] if rev else x,a[::-1] if rev else a,{'question':'edge_shift'})
    d=r['analysis'];review=d['edge']['feature_review']
    assert 7096<d['edge']['energy']<7098 and review['main_edge_assignment']=='unassigned'
    assert r['lens_region'][0]<7098<7112<r['lens_region'][1]
    assert r['evidence']['derivative_feature_only_window_eV'][1]<7112
    assert d['white_line'] is None and d['local_maximum_candidate']['role']=='local_maximum_candidate'

def test_pair_and_multi_do_not_call_moved_pre_feature_a_main_edge_shift():
    r=analyze_xanes(x,b,reference=('A',x,a));c=r['comparisons'][0]
    assert c['derivative_feature_shift_eV']==pytest.approx(4.,abs=.1) and c['edge_shift_eV'] is None and c['white_line_shift_eV'] is None
    v=xanes_zoom_multi(['A','B'],[(x,a),(x,b)],{'question':'edge_shift'})
    assert v['lens_region'][0]<7098<7112<v['lens_region'][1]
    assert v['evidence']['edge_span_eV'] is None and v['evidence']['derivative_feature_span_eV']==pytest.approx(4,abs=.1)

def test_supported_white_line_after_a_clean_step_is_not_mistaken_for_an_early_reversal():
    d=analyze_xanes(x,.08+step(7112)+.31*np.exp(-.5*((x-7119)/1.4)**2))
    assert d['edge'].get('feature_review') is None and d['white_line']

@pytest.mark.parametrize('mode',['local-peak','declining','unsampled'])
def test_readonly_report_returns_observations_not_an_imposed_positive_post_edge(tmp_path,mode):
    xx=x
    if mode=='unsampled':
        mask=(x<=7105)|(x>=7119);xx=x[mask];yy=np.where(xx<7112,.08,1.08)
    else:yy=(.08 if mode=='local-peak' else 1.1-step(7112))+spike(7098)
    f=tmp_path/'observations.csv'
    with f.open('w',newline='') as fd:
        w=csv.writer(fd);w.writerow(['Energy (eV)','Absorption']);w.writerows(zip(xx,yy))
    d=raw_xanes_report(f,expected_sha256=hashlib.sha256(f.read_bytes()).hexdigest())
    assert d['edge_eV'] is None and d['recommended_lens_region'] is None
    e=d['feature_evidence']
    if mode=='unsampled':assert e['sampled_bracket_eV'][0]<7107<7117<e['sampled_bracket_eV'][1]
    else:
        assert e['status']=='no_supported_positive_net_step' and e['observed_post_region_median']==pytest.approx(.08 if mode=='local-peak' else .1,abs=.005)
    if mode=='unsampled':
        with pytest.raises(XanesUnsupportedEdge):xanes_zoom_multi(['A','B'],[(xx,yy),(x,.08+step(7112))],{'question':'edge_shift'})
