# SPDX-License-Identifier: MIT
"""Check the actual native comparison, including categorical identity and editable data."""
from decimal import Decimal
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
from zipfile import ZipFile
import csv
from xml.etree import ElementTree as ET

from openpyxl import Workbook,load_workbook
from pptx import Presentation
import pytest

SCRIPTS=Path(__file__).resolve().parents[1]/'scripts';sys.path.insert(0,str(SCRIPTS))
from reference_chart_figure import verify_chart_tables
Q='按“Batch”列分别统计“01”和“1”两组“Potential (V)”的均值和样本标准差；仅输出一页可编辑 PPT，用柱状图对比均值，在图下表格列出各组 n、均值和样本标准差，不画误差棒。'
HEAD=('Batch','Potential (V)','id')
ROWS=[('1',-.03,8),('01',.21,2),('01 ',8,4),('1',-.07,1),('01',.27,3),('001',None,7),('01',.24,6)]
C='{http://schemas.openxmlformats.org/drawingml/2006/chart}'
def h(p):return sha256(p.read_bytes()).hexdigest()

def cli(q,*flags):
    p=subprocess.run([sys.executable,str(SCRIPTS/'scientific_ppt.py'),'--request',q,'--brief',*map(str,flags)],capture_output=True)
    assert p.stdout,p.stderr
    return json.loads(p.stdout)

def source(tmp,excel):
    p=tmp/('observe.xlsx' if excel else 'observe.csv')
    if excel:
        w=Workbook();w.active.title='Decoy';w.active.append(HEAD);w.active.append(['01',100,1])
        sh=w.create_sheet('实测 第二组')
        for row in [HEAD,*ROWS]:sh.append(row)
        w.save(p)
    else:
        with p.open('w',encoding='utf-8',newline='') as f:csv.writer(f).writerows([HEAD,*ROWS])
    return p

def extract(deck):
    with ZipFile(deck) as z:
        assert not any('/media/' in n or n.startswith('ppt/embeddings/') and n.endswith('.bin') for n in z.namelist())
        embeds=[n for n in z.namelist() if n.startswith('ppt/embeddings/')]
        assert len(embeds)==1 and embeds[0].endswith('.xlsx')
        chart=ET.fromstring(z.read('ppt/charts/chart1.xml'))
        book=load_workbook(BytesIO(z.read(embeds[0])),read_only=True,data_only=False)
        cells=list(book.active.values);book.close()
    plot=chart.find('.//'+C+'barChart')
    assert plot.find(C+'barDir').get('val')=='col' and plot.find(C+'grouping').get('val')=='clustered'
    assert chart.find('.//'+C+'errBars') is None
    ser=plot.find(C+'ser');assert len(plot.findall(C+'ser'))==1 and ser.find(C+'invertIfNegative').get('val')=='0'
    refs=[ser.find(C+k+'/'+C+ref) for k,ref in [('cat','strRef'),('val','numRef')]]
    assert [r.findtext(C+'f') for r in refs]==['Sheet1!$A$2:$A$3','Sheet1!$B$2:$B$3']
    cache=[[pt.findtext(C+'v') for pt in r.findall('.//'+C+'pt')] for r in refs]
    shapes=list(Presentation(deck).slides[0].shapes)
    assert len(shapes)==2 and shapes[0].has_chart and shapes[1].has_table
    return cells,cache,[[c.text for c in row.cells] for row in shapes[1].table.rows]

@pytest.mark.parametrize('excel',[False,True])
def test_chart_workbook_separate_native_sd_table_and_source(tmp_path,excel):
    p=source(tmp_path,excel);old=h(p);out=tmp_path/'comparison.pptx'
    q=Q.replace('按“Batch”','请按工作表“实测 第二组”中“Batch”').replace('分别统计','分别计算').replace('“01”和','“01”与') if excel else Q
    plan=cli(q,'--source',p)
    assert plan['route']=='analysis_jobs_prepare' and plan['source_binding']['state']=='bound_not_executed'
    assert '.pptx' in plan['source_binding']['run_output'] and not out.exists()
    r=cli(q,'--source',p,'--output',out,'--execute')
    assert r['status']=='succeeded' and h(out)==r['result']['sha256'] and set(tmp_path.iterdir())=={p,out}
    m=r['result']['metadata'];report=m['report'];assert not m['host_started'] and not m['bundle'] and m['completion_claim']=='grouped_chart_and_table_candidate'
    summ=report['group_summaries']
    assert [(g['condition'],g['n'],g['first_matching_rows']) for g in summ]==[('01',3,[3,6,8]),('1',2,[2,5])]
    assert h(p)==old==report['source_sha256'] and report['powerpoint_validation']==report['visual_validation']=='not_run'
    cols,cache,tab=extract(out)
    assert [c[0] for c in cols[1:]]==cache[0]==['01','1'] and cols[0]==(None,'Mean: Potential (V)')
    assert tab[0]==['Batch','n','Mean: Potential (V)','Sample SD (n−1): Potential (V)']
    for i,group in enumerate(['01','1']):
        obs=[Decimal(str(v)) for g,v,_ in ROWS if g==group]
        mean=sum(obs)/len(obs);sd=(sum((x-mean)**2 for x in obs)/(len(obs)-1)).sqrt()
        assert Decimal(str(cols[i+1][1]))==Decimal(cache[1][i])==mean
        assert tab[i+1][:2]==[group,str(len(obs))] and Decimal(tab[i+1][2])==mean
        assert Decimal(tab[i+1][3])==pytest.approx(sd,rel=Decimal('5e-12'))
        assert summ[i]['sample_sd']==pytest.approx(float(sd))
    with pytest.raises(ValueError):
        verify_chart_tables(out,[({'id':'Group means','kind':'column'},['Batch',cols[0][1]],[['1',.24],['01',-.05]])])

def test_reordered_plain_language_and_valid_zero_sample_sd(tmp_path):
    q='请按“Batch”列分别计算“1”与“01”两组“Potential (V)”的算术平均值和样本 SD；柱状图只画均值，图下可编辑表格列明每组的 n、均值和样本 SD，不要误差棒；只要一页可编辑 PowerPoint。'
    p=tmp_path/'constant.csv'
    p.write_text('Batch,Potential (V)\n01,0.2\n1,-0.4\n1,-0.4\n01,0.2\n')
    out=tmp_path/'flat.pptx';r=cli(q,'--source',p,'--output',out,'--execute')
    assert r['status']=='succeeded' and set(tmp_path.iterdir())=={p,out}
    cells,cache,table=extract(out)
    assert cache[0]==['1','01'] and [row[3] for row in table[1:]]==['0','0']
    assert [c[1] for c in cells[1:]]==[-.4,.2]


def test_categorical_cache_and_workbook_independently_checked(tmp_path):
    p=source(tmp_path,False);deck=tmp_path/'base.pptx'
    assert cli(Q,'--source',p,'--output',deck,'--execute')['status']=='succeeded'
    entries=[({'id':'Group means','kind':'column'},['Batch','Mean: Potential (V)'],[['01',.24],['1',-.05]])]
    assert verify_chart_tables(deck,entries)['Group means']['cache_and_workbook_rows_match']
    for only in ('cache','workbook'):
        edited=tmp_path/(only+'.pptx')
        with ZipFile(deck) as src,ZipFile(edited,'w') as dst:
            for n in src.namelist():
                blob=src.read(n)
                if only=='cache' and n=='ppt/charts/chart1.xml':
                    assert b'<c:v>01</c:v>' in blob;blob=blob.replace(b'<c:v>01</c:v>',b'<c:v>1</c:v>',1)
                if only=='workbook' and n.startswith('ppt/embeddings/'):
                    book=load_workbook(BytesIO(blob));book.active['A2']=1
                    stream=BytesIO();book.save(stream);blob=stream.getvalue();book.close()
                dst.writestr(n,blob)
        with pytest.raises(ValueError,match='text category'):verify_chart_tables(edited,entries)


def test_no_substitutions_or_noop_deliveries(tmp_path):
    p=source(tmp_path,False);out=tmp_path/'never.pptx'
    for q in [Q.replace('“01”和“1”','“1”和“1”'),Q.replace('“01”和“1”','“ghost”和“1”'),
              Q.replace('用柱状图','用折线图'),Q.replace('不画误差棒','添加标准差误差棒'),
              Q.replace('样本标准差','总体标准差'),Q.replace('n、均值和样本标准差','置信区间和峰位标签')]:
        r=cli(q,'--source',p,'--output',out,'--execute')
        assert r['status']!='succeeded' and not out.exists()
    for flags in [[],['--source',p,'--source',p],['--source',p,'--allow-host'],['--source',p,'--assemble']]:
        assert cli(Q,*flags,'--output',out,'--execute')['status']=='needs_input' and not out.exists()
    assert cli(Q,'--source',p,'--output',tmp_path/'wrong.csv','--execute')['status']=='needs_input'
    p.write_text('Batch,Potential (V),id\n01,0.1,1\n1,0.3,2\n1,0.4,3\n')
    r=cli(Q,'--source',p,'--output',out,'--execute')
    assert r['status']=='failed' and 'two measured rows' in str(r['errors']) and not out.exists()
    out.write_bytes(b'existing')
    assert cli(Q,'--source',p,'--output',out,'--execute')['status']=='needs_input' and out.read_bytes()==b'existing'

@pytest.mark.parametrize('excel',[False,True])
def test_explicit_sample_sd_bars_bind_native_workbook_and_cache(tmp_path,excel):
    p=source(tmp_path,excel);old=h(p);out=tmp_path/'errors.pptx'
    q=Q.replace('不画误差棒','添加样本标准差误差棒')
    if excel:q=q.replace('按“Batch”','按工作表“实测 第二组”中“Batch”')
    r=cli(q,'--source',p,'--output',out,'--execute')
    assert r['status']=='succeeded' and h(p)==old
    report=r['result']['metadata']['report'];assert report['verification']['error_bars']
    chart=Presentation(out).slides[0].shapes[0].chart
    assert chart.chart_title.text_frame.text=='Mean ± sample SD'
    with ZipFile(out) as z:
        xml=ET.fromstring(z.read('ppt/charts/chart1.xml'))
        embed=next(n for n in z.namelist() if n.startswith('ppt/embeddings/'))
        book=load_workbook(BytesIO(z.read(embed)))
        rows=list(book.active.values);book.close()
    expected=[g['sample_sd'] for g in report['group_summaries']]
    assert [row[0] for row in rows[1:]]==['01','1']
    assert rows[0][2]=='Sample SD (n−1): Potential (V)'
    assert [row[2] for row in rows[1:]]==pytest.approx(expected)
    err=xml.find('.//'+C+'errBars')
    assert err.find(C+'errValType').get('val')=='cust'
    for side in ('plus','minus'):
        ref=err.find(C+side+'/'+C+'numRef')
        assert ref.findtext(C+'f')=='Sheet1!$C$2:$C$3'
        assert [float(p.findtext(C+'v')) for p in ref.findall('.//'+C+'pt')]==pytest.approx(expected)

@pytest.mark.parametrize("shifted_across_groups", [False, True])
def test_distinct_source_readings_cannot_collapse_to_flat_sd_or_equal_means(tmp_path, shifted_across_groups):
    # Nanosecond-resolved readings against an absolute epoch: different
    # instants collapse to one binary64. Splitting into groups must not hide it.
    left = ["1700000000.000000001", "1700000000.000000003"]
    right = ["1700000000.000000006", "1700000000.000000008"]
    if shifted_across_groups:
        left[1] = left[0]
        right[1] = right[0]
    p = tmp_path / "source.csv"
    out = tmp_path / "summary.pptx"
    q = Q.replace("Potential (V)", "Arrival (s)").replace("不画误差棒", "添加样本标准差误差棒")
    p.write_text("Batch,Arrival (s)\n"+"".join(f"{label},{v}\n" for label,vs in (("01",left),("1",right)) for v in vs))
    before = h(p)
    result = cli(q, "--source",p,"--output",out,"--execute")
    assert result["status"] == "failed" and "distinct" in str(result["errors"])
    assert not out.exists() and h(p) == before

def test_equal_decimal_spellings_and_unselected_collisions_remain_valid(tmp_path):
    p = tmp_path / "source.csv"
    p.write_text("Batch,Potential (V)\n01,0.2\n01,0.20\n1,-0.4\n1,-4e-1\n"
                 "other,1700000000.000000001\nother,1700000000.000000003\n")
    out = tmp_path / "summary.pptx"
    r = cli(Q, "--source",p,"--output",out,"--execute")
    assert r["status"] == "succeeded"
    _, _, table = extract(out)
    assert [row[3] for row in table[1:]] == ["0","0"]

@pytest.mark.parametrize(('first','second','field'), [
    (('10000000000000000','10000000000000002'), ('10000000000000000','10000000000000000'), 'mean'),
    (('0','10000000000000000'), ('3','10000000000000002'), 'sample SD'),
])
def test_distinct_derived_summaries_cannot_merge_even_when_inputs_are_representable(tmp_path,first,second,field):
    p = tmp_path/'source.csv'
    p.write_text('Batch,Potential (V)\n'+''.join(f'{key},{v}\n' for key,seq in (('01',first),('1',second)) for v in seq))
    out = tmp_path/'summary.pptx'
    r = cli(Q.replace('不画误差棒','添加样本标准差误差棒'),'--source',p,'--output',out,'--execute')
    assert r['status']=='failed' and ('distinct '+field) in str(r['errors']) and not out.exists()

def test_sd_binding_cannot_lose_a_distinction_when_serialized(tmp_path):
    # These two nonzero SDs differ even after conversion to float; a workbook
    # serializer can map both to 1.414213562373095 despite separate chart caches.
    p=tmp_path/'values.csv'
    p.write_text('Batch,Potential (V)\n01,-1\n01,1\n1,-1.0000000000000002\n1,1.0000000000000002\n')
    out=tmp_path/'summary.pptx'
    r=cli(Q.replace('不画误差棒','添加样本标准差误差棒'),'--source',p,'--output',out,'--execute')
    if r['status']=='succeeded':  # A future serializer may preserve the distinction.
        with ZipFile(out) as z:
            w=load_workbook(BytesIO(z.read(next(n for n in z.namelist() if n.startswith('ppt/embeddings/')))))
            assert w.active['C2'].value != w.active['C3'].value
            w.close()
    else:
        assert r['status']=='failed' and 'distinct' in str(r['errors']) and not out.exists()

def test_native_summary_table_does_not_turn_distinct_means_into_identical_text(tmp_path):
    p=tmp_path/'values.csv'
    p.write_text('Batch,Potential (V)\n01,1\n01,1\n1,1.000000000001\n1,1.000000000001\n')
    out=tmp_path/'summary.pptx'
    r=cli(Q,'--source',p,'--output',out,'--execute')
    assert r['status']=='succeeded'
    _,_,table=extract(out)
    assert [Decimal(row[2]) for row in table[1:]] == [Decimal('1'),Decimal('1.000000000001')]
    assert r['result']['metadata']['report']['verification']['table_display_significant_digits']==13
