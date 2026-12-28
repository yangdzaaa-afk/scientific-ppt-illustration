# SPDX-License-Identifier: MIT
"""A prepared modulus spectrum is not a phase plot, component fit, or saved Origin project."""
import json,sys
from pathlib import Path
from hashlib import sha256
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from scientific_ppt import plan_request,run_request
from origin_bode_source import request,bind,build

Q='用 Origin 绘制 Bode 幅值图，输出原生 OPJU。'
EN='Plot a Bode magnitude curve in Origin and save it as a native OPJU.'
def fixture(p):
    data=p/'spectrum.csv';data.write_bytes(b'Freq [Hz],Zmod (ohm),Zimag (ohm)\n500,102.3,-102\n12.5,68,9\n1,125,-120\n')
    c={'id':'view','source':'spectrum.csv','technique':'Bode magnitude','x_unit':'frequencyValues','y_unit':'ohm',
       'axes':['Frequency (Hz)','|Z| (Ω)'],'curves':[{'x':'Freq [Hz]','y':'Zmod (ohm)'}],'y_scale':'log10'}
    f=p/'figure.json';f.write_text(json.dumps({'figures':[{'panels':[c]}]}));return f,data,c
def test_frozen_prepared_values_do_not_imply_host_permission(tmp_path):
    f,t,c=fixture(tmp_path);dst=tmp_path/'none.opju';r=plan_request(EN,sources=[f]);a=r['source_binding']
    assert a['parameters']['rows']==3 and a['parameters']['first_xy']==[500,102.3] and a['parameters']['last_xy']==[1,125]
    assert a['parameters']['axis_scales']==['log10']*2 and a['parameters']['table_sha256']==sha256(t.read_bytes()).hexdigest()
    assert set(r['sources'])=={str(f),str(t)} and a['missing_inputs']==['allow_host']
    assert run_request(Q,sources=[f],destination=dst)['status']=='needs_input' and not dst.exists()
    assert run_request(Q,sources=[f],destination=tmp_path/'bad.pptx',allow_host=True)['status']=='needs_input'
    assert run_request(Q,sources=[f],destination=dst,operations=[])['status']=='needs_input' and not dst.exists()
    if sys.platform!='win32':
        st=run_request(Q,sources=[f],destination=dst,allow_host=True)
        assert st['status']=='failed' and 'Windows' in str(st) and not dst.exists()
    _,wanted=bind(f);frozen={f:wanted['source_sha256'],t:wanted['table_sha256']};t.write_text(t.read_text().replace('102.3','202.3'))
    with pytest.raises(ValueError,match='changed'):build(f,dst,wanted,frozen)
    assert not dst.exists()

def test_other_semantics_do_not_get_magnitude_receipt_and_bad_sources_refuse(tmp_path):
    f,t,c=fixture(tmp_path);dst=tmp_path/'never.opju'
    for other in ('能否'+Q,'不要'+Q,Q+' 然后再画相位图。','只检查 Origin Bode 幅值图，别生成 OPJU','用 Origin 绘制 Bode 相位图，输出原生 OPJU','用 Origin 绘制 Bode 幅值图，保存到 PPT','Build an Origin Bode plot if appropriate.'):
        assert not request(other) and plan_request(other,sources=[f])['route'].get('source_context')!='reviewed_bode_magnitude'
    assert plan_request(Q,sources=[f,t])['route'].get('source_context')!='reviewed_bode_magnitude'
    for change in ({'curves':[{'x':'Freq [Hz]','y':'Zimag (ohm)'}]}, {'axes':['Frequency (kHz)','|Z| (Ω)']},
                   {'x_unit':'log10Values'}, {'curves':[{'x':'Freq [Hz]','y':'Zmod (ohm)','yerr':'sd'}]},
                   {'axes':['Frequency (Hz)','−|Z| (Ω)']},{'technique':'Bode phase'},{'source':'../outside.csv'},
                   {'curves':[{'x':'Freq [Hz]','y':'Zmod (ohm)'}]*2}):
        f.write_text(json.dumps({'figures':[{'panels':[{**c,**change}]}]}))
        plan=plan_request(Q,sources=[f]);assert plan['source_binding']['input_issue']
        assert run_request(Q,sources=[f],destination=dst,allow_host=True)['status']=='needs_input' and not dst.exists()
