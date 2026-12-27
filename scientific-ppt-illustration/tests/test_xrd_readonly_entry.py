# SPDX-License-Identifier: MIT
"""Natural-language CLI vs the established identify command; synthetic signals only."""
from hashlib import sha256
from pathlib import Path
import json
import math
import subprocess
import sys

import pytest

ROOT=Path(__file__).resolve().parents[1]
CLI=ROOT/'scripts/scientific_ppt.py'
Q='只分析附件中的 XRD 扫描，候选物相限定为 Ni，辐射为 Cu Kα。请列出观测峰与候选晶面的匹配证据，不画图，不启动 Origin，不生成 PPT。'


def scan(p, header='2theta (deg),intensity', descending=False, peaks=(44.50,51.85,76.40)):
    rows=[]
    for i in range(901):
        x=35+i*.05
        y=2+.02*x+sum(h*math.exp(-.5*((x-c)/.12)**2) for c,h in zip(peaks,[100,55,36]))
        rows.append(f'{x:.2f},{y:.8f}')
    p.write_text(header+'\n'+'\n'.join(reversed(rows) if descending else rows)+'\n')
    return p


def cli(q, *flags, code=0):
    p=subprocess.run([sys.executable,str(CLI),'--brief','--request',q,*map(str,flags)],capture_output=True)
    assert p.returncode==code,(p.stdout,p.stderr)
    return json.loads(p.stdout)


@pytest.mark.parametrize('descending',[False,True])
def test_direct_and_unified_screen_the_same_declared_scan(tmp_path,descending):
    src=scan(tmp_path/'raw.csv',descending=descending); expected=sha256(src.read_bytes()).hexdigest()
    plan=cli(Q,'--source',src)
    assert plan['source_binding']['state']=='bound_not_executed' and plan['source_binding']['table']['rows']==901
    assert plan['entry']=='scripts/scientific_ppt.py' and 'candidates' not in plan
    direct=subprocess.run([sys.executable,str(ROOT/'scripts/origin_spectra.py'),'identify',str(src),
                           '--phases','Ni','--radiation','CuKa'],capture_output=True,check=True)
    d=json.loads(direct.stdout); report=tmp_path/'review.json'
    j=cli(Q,'--execute','--source',src,'--audit-json',report)
    assert j['status']=='succeeded' and j['result']['path'] is None and j['result']['metadata']['host_started'] is False
    b=j['result']['metadata']['report'];f=json.loads(report.read_text())
    assert sha256(report.read_bytes()).hexdigest()==j['audit_json']['sha256']
    assert b['confirmation']=='none' and b['review_required'] and b['peaks']==3
    assert f['assessment']['confirmation']=='none' and f['declared_cards'][0]['id']=='COD-9008476'
    assert f['source_sha256']==expected==sha256(src.read_bytes()).hexdigest()
    for k in ('peaks','candidates','shared_reflections','assessment','radiation','observed','caveats'):
        assert f[k]==d[k]
    c=b['candidates'][0]
    assert c['status']=='supported' and [x['hkl'] for x in c['match_examples']]==['(111)','(200)','(220)']
    assert set(tmp_path.iterdir())=={src,report}


def test_two_declared_candidates_one_observed_peak_is_not_confirmation(tmp_path):
    f=scan(tmp_path/'weak.csv',peaks=(44.5,))
    q='Only screen the attached XRD scan; candidate phases: Ni and Fe; radiation: CuKa; report hkl matches; no plots.'
    j=cli(q,'--source',f,'--execute')
    r=j['result']['metadata']['report']
    assert r['peaks']==1 and r['confirmation']=='none' and r['review_required']
    assert {c['name'] for c in r['candidates']}=={'Ni','Fe'}
    assert all(c['status']!='supported' for c in r['candidates'])


@pytest.mark.parametrize('old,new',[
    ('，辐射为 Cu Kα',''),('，候选物相限定为 Ni',''),('Ni','Ni_undefined'),
    ('Cu Kα','Cu Kα，使用 Co Kα'),('Cu Kα','波长 1.54'),
    ('不画图','另算各相质量分数'),('不画图','在 40 到 60 度筛选'),('不画图','生成带 hkl 标注的 Origin 工程')])
def test_no_implicit_parameters_partial_outputs_or_phase_claims(tmp_path,old,new):
    f=scan(tmp_path/'raw.csv'); audit=tmp_path/'audit.json'
    j=cli(Q.replace(old,new),'--source',f,'--audit-json',audit,'--execute',code=2)
    assert not audit.exists() and j['result'] is None and j['status']!='succeeded'


@pytest.mark.parametrize('header',['2theta,intensity','2theta (rad),counts','Q (1/A),intensity',
                                  '2theta (deg),Ycalc','2theta (deg),calculated intensity',
                                  '2theta (deg; radiation=CoKa),counts'])
def test_reject_unit_role_radiation_conflict(tmp_path,header):
    f=scan(tmp_path/'bad.csv',header=header)
    a=cli(Q,'--source',f)
    assert a['source_binding']['state']=='invalid_supplied_input' and a['missing_inputs']
    assert cli(Q,'--source',f,'--execute',code=2)['result'] is None


def test_no_substitution_or_file_creation(tmp_path):
    missing=cli(Q)
    assert missing['source_binding']['state']=='needs_input' and 'source' in missing['missing_inputs']
    f=scan(tmp_path/'a.csv');g=scan(tmp_path/'b.csv');o=tmp_path/'no.opju'
    for flags in [[],['--source',f,'--source',g],['--source',f,'--source',f],['--source',f,'--allow-host'],
                  ['--source',f,'--output',o],['--source',f,'--assemble']]:
        j=cli(Q,*flags,'--execute',code=2)
        assert j['result'] is None and not o.exists()
    saved=tmp_path/'existing.json';saved.write_bytes(b'unchanged')
    r=subprocess.run([sys.executable,str(CLI),'--brief','--request',Q,'--source',str(f),'--execute','--audit-json',str(saved)],capture_output=True)
    assert r.returncode!=0 and saved.read_bytes()==b'unchanged'
    for q,route in [('从 XRD 数据自动寻峰，标注晶面，做成可编辑 PPT，候选物相为 Ni，使用 Cu Kα。','xrd_peak_figure'),
                    ('只核对这份 XANES 原始数据的吸收边，给我分析报告','xanes_report')]:
        assert cli(q,'--source',f)['route']==route


def test_no_match_no_relabel_or_implicit_directive(tmp_path):
    f=scan(tmp_path/'flat.csv')
    f.write_text('2theta (deg),intensity\n'+'\n'.join(f'{20+i*.1:.2f},10' for i in range(60)))
    record=tmp_path/'no-evidence.json'
    j=cli(Q,'--source',f,'--execute','--audit-json',record,code=2)
    assert j['result'] is None and not record.exists()
    q='不要分析 XRD 扫描，候选物相为 Ni，使用 Cu Kα。'
    assert cli(q,'--source',f)['route']!='xrd_candidate_report'


def test_frozen_source_changed_after_plan_not_screened(tmp_path):
    sys.path.insert(0,str(ROOT/'scripts'))
    from xrd_readonly import run
    f=scan(tmp_path/'raw.csv'); h=sha256(f.read_bytes()).hexdigest()
    f.write_bytes(f.read_bytes()+b'\n')
    with pytest.raises(ValueError,match='changed'):
        run(f,h,Q)
