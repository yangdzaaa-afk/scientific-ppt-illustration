# SPDX-License-Identifier: MIT
import json,sys
from pathlib import Path
from copy import deepcopy
from hashlib import sha256
from zipfile import ZipFile
from lxml import etree as E
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE,XL_MARKER_STYLE
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Mm,Pt
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from native_panel_grid import request_grid
from native_panel_reference import request,extract
from native_panel_charts import scale_explicit_paint
from scientific_ppt import run_request,_brief_result
from edit_native import N

Q='按“layout.pptx”的命名矩形框拼成一页原生 Figure；panel-a=“front.pptx”；panel-b=“curve.pptx”；保留参考标签。'
def blank(w,h):
 p=Presentation();p.slide_width=Mm(w);p.slide_height=Mm(h);s=p.slides.add_slide(p.slide_layouts[6]);return p,s
def rect(sl,k,box):
 s=sl.shapes.add_shape(MSO_SHAPE.RECTANGLE,*map(Mm,box));s.name=k;s.fill.solid();s.fill.fore_color.rgb=RGBColor.from_string('4A918A');return s
def label(sl,k,box):
 s=sl.shapes.add_textbox(*map(Mm,box));s.name='label-'+k;t=s.text_frame.paragraphs[0].add_run();t.text=k;t.font.name='Arial';t.font.size=Pt(11);t.font.bold=True;t.font.color.rgb=RGBColor.from_string('2C3736');return s
def source(tmp,variant=None):
 d=tmp;template=d/'layout.pptx';f=d/'front.pptx';c=d/'curve.pptx'
 p,s=blank(175,160);a=rect(s,'panel-a',(13,19,75,82));b=rect(s,'panel-b',(102,49,60,67))
 ra=label(s,'a',(12,6,14,8));rb=label(s,'b',(101,37,14,8));rect(s,'private-guide',(8,126,22,6))
 if variant=='missing':b.name='visual-box'
 if variant=='overlap':b.left=Mm(45)
 if variant=='duplicate':rect(s,'panel-a',(90,124,15,12))
 if variant=='rotated':b.rotation=9
 if variant=='hidden':s._element.set('show','0')
 if variant=='multiple':p.slides.add_slide(p.slide_layouts[6])
 if variant=='outside':b.left=Mm(170)
 if variant=='foreign':rect(s,'panel-c',(7,129,26,14))
 if variant=='angle':b._element.spPr.prstGeom.set('prst','ellipse')
 if variant=='wrong-label':rb.text_frame.paragraphs[0].runs[0].text='c'
 if variant=='overlapping-label':rb.left=Mm(12);rb.top=Mm(7)
 if variant=='decorated-label':rb.fill.solid();rb.fill.fore_color.rgb=RGBColor.from_string('FF1111')
 if variant=='nested-dupe':
  nest=s.shapes.add_group_shape();rect(nest,'panel-b',(125,8,10,12))
 p.save(template)
 p,s=blank(80,65);gg=s.shapes.add_group_shape();gg.name='sensor';rect(gg,'chip',(7,11,24,17));rect(gg,'peer',(36,11,15,13));p.save(f)
 p,s=blank(120,80);gg=s.shapes.add_group_shape();gg.name='sensor';rect(gg,'chip',(4,7,9,5));rect(gg,'peer',(19,7,9,5))
 data=CategoryChartData();data.categories=['lo','hi'];data.add_series('series',[3.,8.]);ch=s.shapes.add_chart(XL_CHART_TYPE.LINE_MARKERS,Mm(14),Mm(17),Mm(90),Mm(48),data)
 ch.chart.font.size=Pt(12);ss=ch.chart.series[0];ss.format.line.width=Pt(2);ss.marker.style=XL_MARKER_STYLE.CIRCLE;ss.marker.size=8
 ch.name='curve';p.save(c);return [c,template,f]

@pytest.mark.parametrize('labels',[True,False])
def test_asymmetric_native_reference_layout_uses_whole_page_locked_to_boxes(tmp_path,labels):
 paths=source(tmp_path);raw={p:p.read_bytes() for p in paths};q=Q if labels else Q.replace('保留参考标签','不加标签')
 dest=tmp_path/'new.pptx';r=run_request(q,sources=paths,destination=dest);assert r['status']=='succeeded',r.get('errors')
 report=r['artifacts']['result_1']['metadata']['report'];assert report['mode']=='native_reference_layout' and 'grid' not in report
 assert list(report['reference_layout']['slots_emu'])==['a','b'] and [row['source'] for row in report['panels']]==['front.pptx','curve.pptx']
 shown=_brief_result(r)['result']['metadata']['report']
 assert shown.get('panel_bindings') or shown.get('panels')
 saved=Presentation(dest);assert (saved.slide_width,saved.slide_height)==(Mm(175),Mm(160))
 shapes={v.name:v for v in saved.slides[0].shapes};assert 'private-guide' not in shapes and ('panel-a_label' in shapes)==labels
 # Different aspect preserves the WHOLE donor centered in the slot, not source ink bbox or crop/stretch.
 aa=shapes['panel-a'];assert aa.width==Mm(75) and abs(aa.height-65*75/80*36000)<=1
 assert abs((aa.top+aa.height/2)-(19+41)*36000)<=1
 old=next(s for s in Presentation(paths[0]).slides[0].shapes if s.has_chart).chart
 new=next(s for s in saved.slides[0].shapes if s.has_chart).chart
 assert old.part.chart_workbook.xlsx_part.blob==new.part.chart_workbook.xlsx_part.blob
 assert new.series[0].values==old.series[0].values and new.series[0].marker.size==4
 assert new.font.size==Pt(6) and new.series[0].format.line.width==Pt(1)
 assert all(p.read_bytes()==v for p,v in raw.items())
 if labels:
  sl=Presentation(paths[1]).slides[0];bl=next(s for s in sl.shapes if s.name=='label-b')
  assert E.tostring(bl._element.txBody,method='c14n')==E.tostring(shapes['panel-b_label']._element.txBody,method='c14n')
  edit='只把第1页 panel-b 的“sensor”组内名为“chip”的色块填充改成 RGB(180,110,90)；panel-a 的同名色块、相邻的“peer”、所有文字及图表数据均不改。'
  out=tmp_path/'edited.pptx';assert run_request(edit,sources=[dest],destination=out)['status']=='succeeded'
  with ZipFile(dest) as z,ZipFile(out) as zz:
   assert [k for k in z.namelist() if z.read(k)!=zz.read(k)]==['ppt/slides/slide1.xml']
  for mod in [edit.replace('“sensor”','“unknown”'),edit.replace('“peer”','“missing”')]:
   bad=tmp_path/'bad.pptx';assert run_request(mod,sources=[dest],destination=bad)['status']!='succeeded' and not bad.exists()

@pytest.mark.parametrize('variant',['missing','duplicate','overlap','rotated','hidden','multiple','outside','foreign','angle','wrong-label','overlapping-label','decorated-label','nested-dupe'])
def test_refuse_incomplete_unsafe_or_ambiguous_template(tmp_path,variant):
 paths=source(tmp_path,variant);out=tmp_path/'oops.pptx';r=run_request(Q,sources=paths,destination=out)
 assert r['status']!='succeeded' and not out.exists()

@pytest.mark.parametrize('changed',[lambda q:q.replace('panel-b=','panel-a='),lambda q:q.replace('curve.pptx','front.pptx'),lambda q:q.replace('layout.pptx','unattached.pptx'),lambda q:q.replace('保留参考标签','保留参考标签，不加标签'),lambda q:q+'另改所有轴最大值',lambda q:q+'额外加宽至200mm',lambda q:q.replace('panel-b','panel-z'),lambda q:q+'@2@',lambda q:q+'并裁切到图形边界'])
def test_conflicting_sources_and_unsupported_prose_do_not_fallback_to_grid(changed):
 src=list(map(Path,['curve.pptx','layout.pptx','front.pptx']));assert request(changed(Q),src)['missing']

def test_existing_rectangular_grid_is_not_template_just_because_of_rectangle_in_artwork():
 q='将带矩形框的图组装成 1×2 论文组图';r=request_grid(q,[Path('left.pptx'),Path('right.pptx')])
 assert r['rows']==1 and r['columns']==2 and 'reference_layout' not in r

def test_chart_scaling_never_touches_numeric_series_data_or_percentage_layout():
 chart='http://schemas.openxmlformats.org/drawingml/2006/chart';a='http://schemas.openxmlformats.org/drawingml/2006/main'
 root=E.fromstring(f'<c:chartSpace xmlns:c="{chart}" xmlns:a="{a}"><c:ser><c:marker><c:size val="5"/></c:marker><c:val><c:numLit><c:pt idx="0"><c:v>10.25</c:v></c:pt></c:numLit></c:val></c:ser><a:ln w="12700"/><a:defRPr sz="1200"/></c:chartSpace>')
 assert scale_explicit_paint(root,1.6)=={'marker_size':1,'line_width':1,'font_size':1}
 assert root.find('.//{'+chart+'}v').text=='10.25' and root.find('.//{'+chart+'}size').get('val')=='8'
 with pytest.raises(ValueError):scale_explicit_paint(root,.01)


def test_layout_binding_does_not_inflate_unrequested_template_assets(tmp_path,monkeypatch):
    paths=source(tmp_path);template=paths[1];prs=Presentation(template)
    slide=prs.slides[0];data=CategoryChartData();data.categories=['p','q'];data.add_series('Excluded data',[9.1,7.3])
    slide.shapes.add_chart(XL_CHART_TYPE.LINE,Mm(4),Mm(124),Mm(54),Mm(29),data)
    slide.notes_slide.notes_text_frame.text='Do not use reference notes'
    prs.save(template)
    spec=request(Q,paths)['reference_layout']
    reads=[];original=ZipFile.read
    def observed(archive,name,*args):
        blob=original(archive,name,*args)
        if archive.filename==str(template):reads.append(name)
        return blob
    monkeypatch.setattr(ZipFile,'read',observed)
    bound,_=extract(template,spec,True)
    assert bound['labels']['b']['text']=='b'
    assert set(reads)=={'[Content_Types].xml','_rels/.rels','ppt/presentation.xml',
                       'ppt/_rels/presentation.xml.rels','ppt/slides/slide1.xml'}


@pytest.mark.parametrize('mode',['renamed','wrong-content','external','ambiguous','missing-part'])
def test_layout_binding_follows_only_unique_typed_local_page(tmp_path,mode):
    paths=source(tmp_path);src=paths[1];spec=request(Q,paths)['reference_layout']
    expected=extract(src,spec,True)[0]
    out=tmp_path/'other.pptx';part='ppt/slides/slide1.xml';other='ppt/slides/real-layout.xml'
    with ZipFile(src) as z,ZipFile(out,'w') as zz:
        for n in z.namelist():
            raw=z.read(n)
            if n=='ppt/_rels/presentation.xml.rels':
                el=E.fromstring(raw);rel=next(r for r in el if r.get('Type').endswith('/slide'))
                if mode=='renamed':rel.set('Target','/ppt/slides/real-layout.xml')
                if mode=='external':rel.set('TargetMode','External')
                if mode=='ambiguous':el.append(deepcopy(rel))
                raw=E.tostring(el)
            if n=='[Content_Types].xml':
                el=E.fromstring(raw);rec=next(x for x in el if x.get('PartName')=='/'+part)
                if mode=='wrong-content':rec.set('ContentType','application/xml')
                if mode=='renamed':rec.set('PartName','/'+other)
                raw=E.tostring(el)
            if n==part and mode=='missing-part':continue
            zz.writestr(other if n==part and mode=='renamed' else n,raw)
    if mode=='renamed':
        actual=extract(out,spec,True)[0];assert actual=={**expected,'template':out.name}
    else:
        with pytest.raises(ValueError):extract(out,spec,True)
