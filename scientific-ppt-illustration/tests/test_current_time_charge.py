# SPDX-License-Identifier: MIT
"""A·s=C: preserve signs, actual unequal time steps, and explicit acquisition boundaries."""
from pathlib import Path
import sys,json
from zipfile import ZipFile

from pptx import Presentation
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from current_time_charge import source,request
from scientific_ppt import run_request

Q="请用这份计时电流表，保留原时间采样、单位和电流符号，按表中采集段分别计算观测区间的有符号电荷积分，并生成原生可编辑 I–t PPT。"
H="Time (ms),Current (mA),Acquisition segment\n";BODY="0,-2,p1\n10,4,p1\n40,-2,p1\n1000,-8,p2\n1100,2,p2\n"
def test_measured_gap_nonuniform_and_signed_through_natural_entry(tmp_path):
    p=tmp_path/'step.csv';p.write_text(H+BODY);out=tmp_path/'deliver';r=run_request(Q,sources=[p],destination=out)
    assert r['status']=='succeeded',r
    rec=json.loads((out/'charge.json').read_text())
    assert [g['signed_C'] for g in rec['intervals']]==[4e-5,-3e-4] and rec['signed_charge_C']==-2.6e-4
    assert rec['time_unit']=='ms' and rec['current_unit']=='mA' and rec['basis']=='measured'
    assert 'signed_C' in (out/'charge.csv').read_text()
    c=next(s.chart for s in Presentation(out/'figure.pptx').slides[0].shapes if s.has_chart)
    assert len(c.series)==1 and c._chartSpace.xpath('.//c:dispBlanksAs/@val')==['gap']
    assert c._chartSpace.xpath('.//c:yVal//c:pt/@idx')==['0','1','2','4','5']
    assert p.read_text()==H+BODY

@pytest.mark.parametrize('head,body,extra',[
    (H,BODY.replace('1100,','1000,'),''),(H,BODY.replace('1000,-8,p2','1000,-8,p1'),''),
    (H,BODY.replace('1000,-8,p2','1000,-8,p2').replace('1100,2,p2','1100,2,p1'),''),
    (H,BODY.replace('10,4','-10,4'),''),
    (H,BODY.replace('10,4','10,NaN'),''),(H,BODY.replace('10,4','10,'),''),
    (H.replace('mA','mA/cm²'),BODY,''),(H.replace('ms','V'),BODY,''),
    (H.replace('Acquisition segment','Selected window'),BODY,''),
    (H,BODY,'平滑处理'),(H,BODY,'求绝对值'),(H,BODY,'计算法拉第效率'),(H,BODY,'用 iR 补偿'),
    (H,BODY,'只分析，不要出图'),(H,BODY,'对空档进行插值'),
])
def test_refuse_false_sign_units_boundaries_and_extra_processing(tmp_path,head,body,extra):
    p=tmp_path/'step.csv';p.write_text(head+body);q=Q+extra
    r=run_request(q,sources=[p],destination=tmp_path/'out')
    assert r['status']!='succeeded' and not (tmp_path/'out/figure.pptx').exists()

def test_unsegmented_time_requires_explicit_continuity(tmp_path):
    p=tmp_path/'trace.csv';p.write_text('Time (s),Current (µA)\n2,1\n5,-3\n')
    q='用这份计时电流表，计算观测区间电荷积分并出原生可编辑 I–t 图。'
    with pytest.raises(ValueError):source(p,request(q))
    c=source(p,request(q+'确认单段连续采集。'))[2]
    assert c['signed_charge_C']==-3e-6 and c['basis']=='single'

def test_decimal_native_collision_never_erases_signal(tmp_path):
    p=tmp_path/'valid.csv';p.write_text(H+'0,10000000000000000,a\n10,10000000000000001,a\n')
    with pytest.raises(ValueError,match='collapse'):source(p,request(Q))
