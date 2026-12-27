# SPDX-License-Identifier: MIT
from pathlib import Path
from io import BytesIO
from zipfile import ZipFile
from openpyxl import load_workbook
from lxml import etree as E
import pytest,sys
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'scripts'))
from scientific_ppt import plan_request, run_request
from held_xy import verify

Q='把两份 CSV 画成一张可编辑的 XY 图。第一份后阶梯线，新值从该时刻起保持；第二份只画方点不连线，各用各自的 X。纵轴为“Flux (L/s)”，显示原生图例。'
STATE='Time (min),Set flux (L/s)\n-2,1.25\n4,3.5\n4,2.5\n8,1.25\n'
POINTS='Time (min),Measured flux [L/s]\n1,1.4\n6.2,2.6\n'
def source(tmp,one=STATE,two=POINTS):
    p,q=tmp/'first.csv',tmp/'second.csv';p.write_text(one);q.write_text(two);return [p,q]

@pytest.mark.parametrize('pre',[True,False])
def test_original_sheet_helper_formulas_independent_cache_and_legend(tmp_path,pre):
    q=(Q.replace('后阶梯','前阶梯').replace('新值从该时刻起保持','新值保持至该时刻') if pre else Q)
    files=source(tmp_path);output=tmp_path/'chart.pptx';before=[p.read_bytes()for p in files]
    b=plan_request(q,sources=files)['source_binding'];assert b['state']=='bound_not_executed' and b['mode']=='tabular_held_xy'
    st=run_request(q,sources=files,destination=output);assert st['status']=='succeeded' and [p.read_bytes()for p in files]==before
    with ZipFile(output)as z:
        assert not any(n.startswith('ppt/media/')for n in z.namelist())
        ch=E.fromstring(z.read('ppt/charts/chart1.xml'));data=z.read(next(n for n in z.namelist() if n.endswith('.xlsx')))
    ns=ch.nsmap;ser=sorted(ch.xpath('.//c:ser',namespaces=ns),key=lambda s:int(s.find('c:idx',ns).get('val')))
    x,y=([float(v)for v in ser[0].xpath('./c:'+dim+'/c:numRef/c:numCache/c:pt/c:v/text()',namespaces=ns)]for dim in('xVal','yVal'))
    assert x==([-2,-2,4,4,4,4,8] if pre else [-2,4,4,4,4,8,8])
    assert y==([1.25,3.5,3.5,2.5,2.5,1.25,1.25] if pre else [1.25,1.25,3.5,3.5,2.5,2.5,1.25])
    assert all(a==c or b==d for (a,b),(c,d)in zip(zip(x,y),zip(x[1:],y[1:])))
    assert ser[1].xpath('./c:spPr/a:ln/a:noFill',namespaces=ns) and ser[1].xpath('./c:marker/c:symbol/@val',namespaces=ns)==['square']
    assert len(ch.xpath('.//c:legend',namespaces=ns))==1 and not ch.xpath('.//c:legendEntry',namespaces=ns)
    wb=load_workbook(BytesIO(data));assert wb.sheetnames==['Source','StepVertices']
    assert list(wb['Source'].values)==[('Time (min)','Set flux (L/s)','Time (min)','Measured flux [L/s]'),(-2,1.25,1,1.4),(4,3.5,6.2,2.6),(4,2.5,None,None),(8,1.25,None,None)]
    assert wb['StepVertices']['A3'].value==('=Source!A2' if pre else '=Source!A3')
    assert wb['StepVertices']['B3'].value==('=Source!B3' if pre else '=Source!B2');wb.close()

@pytest.mark.parametrize('problem',['ambiguous hold','conflicting hold','unsorted','different X','unit','extra command','readonly','extra source','duplicate source','empty points','precision','single state','units absent','forbidden options'])
def test_uncertain_inputs_do_not_write(tmp_path,problem):
    q=Q;a,b=STATE,POINTS
    if problem=='ambiguous hold':q=q.replace('后阶梯','阶梯').replace('，新值从该时刻起保持','')
    if problem=='conflicting hold':q=q.replace('后阶梯','前阶梯')
    if problem=='unsorted':a=a.replace('8,1.25','1,1.25')
    if problem=='different X':b=b.replace('(min)','(s)')
    if problem=='unit':b=b.replace('[L/s]','[L/min]')
    if problem=='units absent':a=a.replace(' (L/s)','');b=b.replace(' [L/s]','');q=q.replace(' (L/s)','')
    if problem=='extra command':q+='再加误差线。'
    if problem=='readonly':q='只检查，不要出图。'+q
    if problem=='empty points':b=b.splitlines()[0]+'\n'
    if problem=='precision':a=a.replace('4,2.5','4.00000000000000000001,2.5')
    if problem=='single state':a='Time (min),Set flux (L/s)\n0,1\n'
    files=source(tmp_path,a,b)
    if problem=='extra source':
        p=tmp_path/'third.csv';p.write_text(b);files.append(p)
    if problem=='duplicate source':files.append(files[0])
    dst=tmp_path/'no.pptx'
    st=run_request(q,sources=files,destination=dst,allow_host=problem=='forbidden options')
    assert st['status']!='succeeded' and not dst.exists()

@pytest.mark.parametrize('many',[False,True])
def test_marker_file_can_contain_one_or_many_original_unsorted_points(tmp_path,many):
    vals=[(i%3,i*.5)for i in range(12 if many else 1)]
    files=source(tmp_path,two='Time (min),Measured flux (L/s)\n'+''.join(f'{x},{y}\n'for x,y in vals))
    dst=tmp_path/'series.pptx';st=run_request(Q.replace('显示原生图例','两组同色，保留原生图例'),sources=files,destination=dst)
    assert st['status']=='succeeded' and st['artifacts']['result_1']['metadata']['report']['source_rows']==[4,len(vals)]

def test_damaged_saved_marker_connection_not_mistaken_for_marker_only(tmp_path):
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from held_xy import read
    files=source(tmp_path);out=tmp_path/'valid.pptx'
    assert run_request(Q,sources=files,destination=out)['status']=='succeeded'
    p=Presentation(out);p.slides[0].shapes[0].chart.series[1].format.line.color.rgb=RGBColor(1,2,3)
    damaged=tmp_path/'new-line.pptx';p.save(damaged)
    spec,rows=read(Q,files,with_rows=True)
    with pytest.raises(ValueError):verify(damaged,spec,rows)
