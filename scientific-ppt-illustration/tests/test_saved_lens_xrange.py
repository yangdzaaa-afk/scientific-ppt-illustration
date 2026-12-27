# SPDX-License-Identifier: MIT
"""Saved OPJU request and transaction contracts. Only the opt-in Windows test activates Origin."""
import contextlib
from copy import deepcopy
import hashlib
import os
from pathlib import Path
import re
import sys
from unittest.mock import patch

import pytest

K=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(K/"scripts"))
import origin_lens as lens
import origin_projects
from scientific_ppt import run_request,plan_request
Q="把已保存的 Origin 工程的取样圈范围改为 8978 至 8987 eV，保持放大窗联动，保留原始数据。"
SOURCE=K.parent/"docs/gallery/output/xas/projects/panel_xanes.opju"
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()


@pytest.mark.parametrize("q,bounds",[(Q,[8978.,8987.]),(Q.replace("8978 至 8987 eV","8.978 至 8.987 keV"),[8978.,8987.]),
    (Q.replace("8978 至 8987","8981 至 8992"),[8981.,8992.]),(Q.replace("范围改为","移到"),[8978.,8987.])])
def test_two_different_saved_intervals_do_not_dispatch_to_upgrade(tmp_path,q,bounds):
    output=tmp_path/'next.opju';before=sha(SOURCE)
    b=plan_request(q,sources=[SOURCE])['source_binding'];assert b['state']=='bound_not_executed' and b['parameters']['x_range_eV']==bounds
    st=run_request(q,sources=[SOURCE],destination=output);args=st['nodes'][2]['metadata']['execution']
    assert st['status']=='needs_input' and args['saved_lens_range']==b['parameters']
    with patch.object(lens,'upgrade') as upgrade,patch.object(lens,'set_saved_xrange',side_effect=ValueError("stop before native Origin")) as setter:
        r=run_request(q,sources=[SOURCE],destination=output,allow_host=True)
    assert r['status']!='succeeded' and not upgrade.called
    setter.assert_called_once_with(SOURCE,output,bounds,source_sha256=before)
    assert not output.exists() and sha(SOURCE)==before


@pytest.mark.parametrize("text",["8987 至 8978 eV","8978 至 8978 eV","8978 至 8987","8978 至 8987 nm",
                                "8978 至 8987 eV 和 8991 至 8994 eV","峰顶"])
def test_unbound_range_does_not_repair_events_as_substitute(tmp_path,text):
    q=Q.replace("8978 至 8987 eV",text);op=tmp_path/'never.opju'
    with patch.object(lens,'origin_session',side_effect=AssertionError('unexpected host')),patch.object(lens,'upgrade') as wrong:
        s=run_request(q,sources=[SOURCE],destination=op,allow_host=True)
    assert s['status']=='needs_input' and not wrong.called and not op.exists()

@pytest.mark.parametrize("mode",['extra','raw-first','opju-first','bad-magic','ops','renderer'])
def test_explicit_single_job_cannot_be_enlarged(tmp_path,mode):
    f=tmp_path/'extra.csv';f.write_text('x,y\n1,2\n2,3\n')
    sources=[SOURCE];q=Q;kwargs={};out=tmp_path/'out.opju'
    if mode=='extra':q=Q.replace('保留原始数据','保留原始数据，并改变颜色')
    if mode=='raw-first':sources=[f,SOURCE]
    if mode=='opju-first':sources=[SOURCE,f]
    if mode=='bad-magic':sources=[tmp_path/'raw.opju'];sources[0].write_bytes(b'not a native file')
    if mode=='ops':kwargs['operations']=[]
    if mode=='renderer':kwargs['renderer']='direct'
    with patch.object(lens,'origin_session',side_effect=AssertionError('unexpected host')),patch.object(lens,'upgrade') as wrong:
        s=run_request(q,sources=sources,destination=out,allow_host=True,**kwargs)
    assert s['status']=='needs_input' and not wrong.called and not out.exists()


@pytest.mark.parametrize("unit,label,answer",[("eV","Energy","eV"),("","Energy_eV","eV"),("","Binding Energy (eV)","eV"),("keV","E [keV]","keV"),("","E (keV)","keV")])
def test_plotted_column_evidence(unit,label,answer):assert lens._saved_axis_unit(unit,label)==answer
@pytest.mark.parametrize("unit,label",[("","E"),("","x"),("V","Voltage"),("keV","E_eV"),("eV","Energy (meV)"),("","time (s)")])
def test_bad_units_not_guessed(unit,label):
    with pytest.raises(ValueError):lens._saved_axis_unit(unit,label)


class Layer:
    def __init__(self,op,i):self.op=op;self.i=i;self.calls=[]
    def activate(self):self.op.active=self.i
    def get_int(self,key):return 200 if key.endswith('.pid') else 0
    def axis(self,key):return type('Axis',(),{'scale':1})()
    def plot_list(self):return ['A','B']
    def lt_exec(self,cmd):self.calls.append(cmd)
class Graph(list):pass
class Probe:
    """A test adapter for the read-only C return contract, not a native data read."""
    def __init__(self,fault=None,unit='eV'):
        self.fault=fault;self.unit=unit;self.vars={};self.active=0;self.ranges=[]
    def get_lt_str(self,k):return self.vars.get(k,'')
    def set_lt_str(self,k,v):self.vars[k]=v
    def lt_float(self,expr):
        if expr.startswith('run.LoadOC'):return 1 if self.fault=='compile' else 0
        i,check,left,right=expr[expr.index('(')+1:-1].split(',');i=int(i)
        if int(check):
            self.ranges.append((float(left),float(right)))
            return 0 if self.fault=='no-samples' else 1
        for k,val in {'X':'Book1_A' if self.active==0 or self.fault!='different-x' else 'Book2_A',
                      'Y':'Book1_'+str(i),'Rows':'0:20:0:20' if self.active==0 or self.fault!='different-rows' else '1:20:1:20',
                      'Unit':self.unit,'Label':'Energy'}.items():self.vars['spiLensPlot'+k]=val
        return 1

@pytest.mark.parametrize("fault",['compile','different-x','different-rows','no-samples','unknown-unit'])
def test_plotted_xy_binding_negative_controls_restore_probe_variables(fault):
    p=Probe(fault,'?' if fault=='unknown-unit' else 'eV');p.vars['spiLensPlotX']='saved'
    graph=Graph([Layer(p,0),Layer(p,1)])
    with pytest.raises(ValueError):lens._saved_plot_binding(p,graph,[8978.,8987.])
    assert p.vars['spiLensPlotX']=='saved'
def test_kev_column_coordinates_not_an_ev_axis_title():
    op=Probe(unit='keV');g=Graph([Layer(op,0),Layer(op,1)])
    result=lens._saved_plot_binding(op,g,[8978.,8987.])
    assert len(result)==2 and op.ranges==[(8.978,8.987)]*4
@pytest.mark.parametrize("event,prefix",[(lens.EVENT,'SampleRing.dx=9;SampleRing.x=8982.5;'),(lens.EDGE_EVENT,'SampleRing.x2=8987;SampleRing.x1=8978;')])
def test_known_event_only_no_y_or_window_overwrites(event,prefix):
    main=Layer(Probe(),0);lens._set_ring_x(main,event,8978.,8987.,8970.)
    assert main.calls==[prefix+'SampleRing.run();']
    with pytest.raises(ValueError):lens._set_ring_x(main,'unknown script',8978,8987,8970)

@pytest.mark.parametrize("fault",[None,'unchanged','ring-stale','window','legend','y','wrong-graph','data','source-pin','already','outside'])
def test_disposable_transaction_verifies_before_publication(tmp_path,monkeypatch,fault):
    # Deliberately isolated state-machine adapter. Never generate or claim a native project here.
    source=tmp_path/'copy.opju';source.write_bytes(SOURCE.read_bytes());out=tmp_path/'candidate.opju';pin=sha(source)
    base={'region':[8971.,8975.,.1,.9],'ring':[8971.,8975.,.1,.9],'main_axes':[[8970,9000,5],[0,1,.1]],
        'window':[5,6,30,30], 'legend':['native linked rows'], 'binding':[('Book1_A','Book1_B','0:30:0:30','eV','Energy','eV')],
        'sample_event':lens.EVENT,'detail_event':lens.WINDOW_EVENT}
    if fault=='already':base['region'][:2]=base['ring'][:2]=[8978.,8987.]
    class Project:
        active=0
        def __init__(self):self.state=deepcopy(base);self.reopened=False;self.saved=False;self.g=Graph([None,None]);self.g.name='Graph1';self.g.activate=lambda:None
        def new(self):pass
        def open(self,p):
            self.reopened=self.saved
            if self.reopened and fault=='wrong-graph':self.g.name='Wrong'
            return True
        def graph_list(self,k):return [self.g]
        def save(self,p):
            Path(p).write_bytes(b'synthetic test adapter only');self.saved=True;return True
    p=Project()
    monkeypatch.setattr(lens,'_saved_native_session',lambda:contextlib.nullcontext(p))
    monkeypatch.setattr(lens,'_saved_range_state',lambda op,g,b:deepcopy(op.state))
    monkeypatch.setattr(origin_projects,'fingerprint',lambda op:'other' if fault=='data' and op.reopened else 'same')
    def move(layer,event,lo,hi,old):
        if fault=='unchanged':return
        p.state['region'][:2]=[lo,hi]
        if fault!='ring-stale':p.state['ring'][:2]=[lo,hi]
        if fault=='window':p.state['window'][1]+=2
        if fault=='legend':p.state['legend']=['changed']
        if fault=='y':p.state['region'][3]+=1
    monkeypatch.setattr(lens,'_set_ring_x',move)
    bounds=[8978.,8987.] if fault!='outside' else [8960.,8975.]
    if fault:
        with pytest.raises(ValueError):lens.set_saved_xrange(source,out,bounds,source_sha256='bad' if fault=='source-pin' else pin)
        assert not out.exists()
    else:
        result=lens.set_saved_xrange(source,out,bounds,source_sha256=pin)
        assert result['reopened_region']==[8978.,8987.,.1,.9] and result['mouse_drag']=='not_tested'
    assert sha(source)==pin

@pytest.mark.skipif(sys.platform!='win32' or os.environ.get('SPI_TEST_PRIVATE_ORIGIN')!='1',reason='requires authorized private Windows Origin')
@pytest.mark.parametrize("edge_event",[False,True])
def test_native_create_then_set_and_reopen_requested_range(tmp_path,edge_event):
    src=tmp_path/'s.csv';src.write_text('Energy_eV,A,B\n'+''.join(f'{x},{(x-8960)/50},{(x-8960)/60}\n' for x in range(8970,9001)))
    original=tmp_path/'lens.opju';lens.build(src,original,[8971,8976,.2,.5],[65,6,22],axes={"x":{"scale":"linear"}} if edge_event else None);before=sha(original)
    result=run_request(Q,sources=[original],destination=tmp_path/'new.opju',allow_host=True)
    assert result['status']=='succeeded' and sha(original)==before
    native=result['artifacts']['result_1']['metadata']['report']
    assert native['reopened_region'][:2]==pytest.approx([8978,8987]) and native['reopened_ring'][:2]==pytest.approx([8978,8987])

    assert native["reopened_region"][2:] == native["original_region"][2:] == [.2, .5]
    assert native["reopened_ring"][:2] == pytest.approx([8978, 8987], rel=0, abs=9e-7)
    assert native["ring_vertical"][1] > 0


def test_edge_roundtrip_requires_unchanged_native_geometry_and_exact_live_y():
    before = dict(sample_event=lens.EDGE_EVENT, linear_y=True, ring=[1, 2, 0., 1.],
                  ring_vertical=[200., 1024., .5, 1.])
    live = dict(before, ring=[3, 4, 0., 1.])
    reopened = dict(live, ring=[3, 4, .00001, 1.00001])
    assert lens._same_ring_y(before, live)
    assert lens._same_ring_y(before, reopened, live)
    assert not lens._same_ring_y(before, reopened)
    assert not lens._same_ring_y(dict(before, linear_y=False), reopened, live)
    assert not lens._same_ring_y(dict(before, sample_event=lens.EVENT), reopened, live)
    assert not lens._same_ring_y(before, dict(live, ring=[3, 4, 0., 1 + .5/1024]), live)
    for k in range(4):
        moved = deepcopy(live)
        moved["ring_vertical"][k] += 1
        assert not lens._same_ring_y(before, moved)
        assert not lens._same_ring_y(before, moved, live)

@pytest.mark.parametrize("unit,literal,native", [
    ("keV","8.101 至 8.139 keV",[8.101,8.139]),
    ("eV","8.101 至 8.139 keV",[8101.,8139.]),
    ("keV","9.877992401395176 至 9.9 keV",[9.877992401395176,9.9]),
    ("keV","9877.992401395176 至 9900 eV",[9.877992401395176,9.9]),
])
def test_request_keeps_original_digits_until_verified_native_unit(tmp_path,unit,literal,native):
    q=Q.replace("8978 至 8987 eV",literal)
    op=Probe(unit=unit);graph=Graph([Layer(op,0),Layer(op,1)])
    def inspect_binding(src,out,bounds,**kw):
        lens._saved_plot_binding(op,graph,bounds)
        raise ValueError("pre-host coordinate probe only")
    output=tmp_path/"unwritten.opju";before=sha(SOURCE)
    with patch.object(lens,"set_saved_xrange",side_effect=inspect_binding):
        result=run_request(q,sources=[SOURCE],destination=output,allow_host=True)
    assert result["status"]!="succeeded" and not output.exists() and sha(SOURCE)==before
    assert op.ranges==[tuple(native)]*4
