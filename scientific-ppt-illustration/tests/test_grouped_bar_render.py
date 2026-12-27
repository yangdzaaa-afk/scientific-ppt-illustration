# SPDX-License-Identifier: MIT
"""Physical bar endpoints from independent PDF rendering; caches alone cannot reveal mirroring."""
import json
from pathlib import Path
import re
import shutil
from statistics import linear_regression
import subprocess
import sys

import pytest

SCRIPTS=Path(__file__).resolve().parents[1]/'scripts'
Q='按“Condition”列分别统计“a”和“b”两组“Voltage (V)”的均值和样本标准差；仅输出一页可编辑 PPT，用柱状图对比均值，在图下表格列出各组 n、均值和样本标准差，不画误差棒。'

def measured_bars(path, expected):
    """Fit visible tick centres to axis values, then read the two actual painted rectangles."""
    fitz=pytest.importorskip('fitz')
    with fitz.open(path) as doc:
        page=doc[0]
        bars=sorted((d['rect'] for d in page.get_drawings()
                     if d.get('fill') and all(abs(v-17/255)<.002 for v in d['fill'])
                     and d['rect'].width>40 and d['rect'].height>1),key=lambda r:r.x0)
        assert len(bars)==2
        ticks=[(float(w[4]),(w[1]+w[3])/2) for w in page.get_text('words')
               if w[2]<bars[0].x0-8 and w[3]<page.rect.height*.65
               and re.fullmatch(r'[+-]?\d+(?:\.\d+)?',w[4])]
        assert len(ticks)>=3 and any(v==0 for v,_ in ticks)
        fit=linear_regression(*zip(*ticks));assert fit.slope<0
        assert max(abs(y-(fit.slope*v+fit.intercept)) for v,y in ticks)<1.
        evidence=[]
        for bar,value in zip(bars,expected,strict=True):
            ends=[bar.y0,bar.y1];baseline=min(ends,key=lambda y:abs(y-fit.intercept))
            tip=max(ends,key=lambda y:abs(y-fit.intercept))
            assert abs(baseline-fit.intercept)<1.2
            assert abs(tip-(fit.slope*value+fit.intercept))<1.2
            assert (tip<baseline)==(value>0)
            evidence.append(dict(value=value,zero_y_pt=baseline,tip_y_pt=tip,
                                 from_visible_ticks=(tip-fit.intercept)/fit.slope))
        return evidence

def test_rendered_signed_columns_and_one_sided_zero_baseline(tmp_path):
    exe=shutil.which('soffice') or shutil.which('libreoffice')
    if not exe:pytest.skip('optional host-free LibreOffice renderer not installed')
    pytest.importorskip('fitz')
    sets={'negative-first':(-.30,.34),'negative-second':(.24,-.05),'all-positive':(.30,.34),'all-negative':(-.30,-.34)}
    decks=[];out=tmp_path/'pdf';out.mkdir()
    for name,values in sets.items():
        src=tmp_path/(name+'.csv');deck=tmp_path/(name+'.pptx')
        src.write_text('Condition,Voltage (V)\n'+''.join(f'{g},{v}\n' for g,v in zip('ab',values) for _ in range(2)))
        ret=subprocess.run([sys.executable,str(SCRIPTS/'scientific_ppt.py'),'--brief','--request',Q,'--source',str(src),'--execute','--output',str(deck)],capture_output=True,check=True)
        assert json.loads(ret.stdout)['status']=='succeeded'
        decks.append(str(deck))
    subprocess.run([exe,'-env:UserInstallation='+(tmp_path/'profile').as_uri(),'--headless','--convert-to','pdf','--outdir',str(out),*decks],
                   check=True,capture_output=True,timeout=120)
    for name,values in sets.items():
        measured_bars(out/(name+'.pdf'),values)

def test_rendered_custom_sd_caps_are_not_clipped_and_match_source(tmp_path):
    exe=shutil.which('soffice') or shutil.which('libreoffice')
    if not exe:pytest.skip('optional host-free LibreOffice renderer not installed')
    fitz=pytest.importorskip('fitz')
    import statistics
    sets={'positive':((12,16,18),(4,7,5)), 'signed':((-3,1,2),(-8,-5,-4))}
    q=Q.replace('不画误差棒','添加样本标准差误差棒')
    decks=[];out=tmp_path/'pdf';out.mkdir()
    for name,groups in sets.items():
        src=tmp_path/(name+'.csv');deck=tmp_path/(name+'.pptx')
        src.write_text('Condition,Voltage (V)\n'+''.join(f'{g},{v}\n' for g,values in zip('ab',groups) for v in values))
        ret=subprocess.run([sys.executable,str(SCRIPTS/'scientific_ppt.py'),'--brief','--request',q,'--source',str(src),'--execute','--output',str(deck)],capture_output=True,check=True)
        assert json.loads(ret.stdout)['status']=='succeeded'
        decks.append(str(deck))
    subprocess.run([exe,'-env:UserInstallation='+(tmp_path/'profile').as_uri(),'--headless','--convert-to','pdf','--outdir',str(out),*decks],
                   check=True,capture_output=True,timeout=120)
    for name,groups in sets.items():
        with fitz.open(out/(name+'.pdf')) as doc:
            page=doc[0]
            ticks=[(float(w[4].replace('−','-')),(w[1]+w[3])/2) for w in page.get_text('words')
                   if w[2]<page.rect.width*.22 and w[3]<page.rect.height*.6
                   and re.fullmatch(r'[+−-]?\d+(?:\.\d+)?',w[4])]
            assert len(ticks)>=3 and any(v==0 for v,_ in ticks)
            fit=linear_regression(*zip(*ticks));assert fit.slope<0
            assert max(abs(y-(fit.slope*v+fit.intercept)) for v,y in ticks)<1.5
            # Custom error stems are vertical black paths at the category centres.
            stems=sorted((d['rect'] for d in page.get_drawings() if d['type']=='s'
                          and d['color']==(0.,0.,0.) and d['rect'].width<.1
                          and d['rect'].height>4 and page.rect.width*.25<d['rect'].x0<page.rect.width*.75
                          and d['rect'].y1<page.rect.height*.6),key=lambda r:r.x0)
            assert len(stems)==2
            for stem,values in zip(stems,groups,strict=True):
                mean,sd=statistics.mean(values),statistics.stdev(values)
                assert abs(stem.y0-(fit.slope*(mean+sd)+fit.intercept))<1.5
                assert abs(stem.y1-(fit.slope*(mean-sd)+fit.intercept))<1.5
                for y in (stem.y0,stem.y1):
                    assert any(abs(d['rect'].y0-y)<.15 and abs(d['rect'].y1-y)<.15
                               and d['rect'].x0<stem.x0<d['rect'].x1 and 2<d['rect'].width<12
                               for d in page.get_drawings())
