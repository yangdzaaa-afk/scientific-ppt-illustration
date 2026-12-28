# SPDX-License-Identifier: MIT
"""A native table is a figure object, not an OLE payload or a chart worksheet."""
import sys
from pathlib import Path
from zipfile import ZipFile

import pytest
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE
from pptx.util import Mm, Pt
from lxml import etree as ET

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
from scientific_ppt import run_request
from native_panel_tables import digest
from office_zip import rewrite
from origin_package import A, P

REQUEST = '把两份单页 PPT 拼成一页 1×2 文章 Figure，按顺序加 a–b 面板标签，保留原生图表和可编辑对象'

def donor(path, *, chart=False, variant=None):
    p=Presentation(); p.slide_width=Mm(172);p.slide_height=Mm(100)
    s=p.slides.add_slide(p.slide_layouts[6])
    t=s.shapes.add_table(2,2,Mm(12),Mm(48),Mm(130),Mm(35));t.name='Measurements'
    t.table.columns[0].width=Mm(87);t.table.columns[1].width=Mm(43)
    t.table.rows[0].height=Mm(14);t.table.rows[1].height=Mm(21)
    for row,values in enumerate((('Specimen','Mass (g)'),('B-07' if chart else 'K-11','2.43' if chart else '0.63'))):
        for col,txt in enumerate(values):
            cell=t.table.cell(row,col);cell.text=txt;run=cell.text_frame.paragraphs[0].runs[0]
            run.font.size=Pt(19 if row==0 else 14);run.font.name='Arial';run.font.italic=not row
            cell.margin_left=Mm(3);cell.fill.solid();cell.fill.fore_color.rgb=RGBColor.from_string('457359' if row==0 else 'EAF2CB')
    if variant=='merge':t.table.cell(0,0).merge(t.table.cell(0,1))
    if variant=='link':t.table.cell(1,0).text_frame.paragraphs[0].runs[0].hyperlink.address='https://example.org/'
    if variant=='rotate':t.rotation=20
    if variant=='auto-size':t.table.cell(1,0).text_frame.paragraphs[0].runs[0].font.size=None
    if variant=='custom-style':t.table._tbl.find(A+'tblPr/'+A+'tableStyleId').text='{00000000-0000-0000-0000-000000000000}'
    if variant=='nested':s.shapes.add_group_shape([t])
    if chart:
        data=CategoryChartData();data.categories=['I','II'];data.add_series('Delta',[-2.3,1.8])
        ch=s.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED,Mm(12),Mm(7),Mm(128),Mm(35),data);ch.name='Delta'
        ch.chart.font.size=Pt(12)
        label=s.shapes.add_textbox(Mm(13),Mm(85),Mm(35),Mm(8));label.name='Witness';label.text='dry';label.text_frame.paragraphs[0].runs[0].font.size=Pt(14)
    p.save(path);return path

def test_native_table_and_chart_remain_independent_editable_objects(tmp_path):
    a=donor(tmp_path/'a.pptx',chart=True);b=donor(tmp_path/'b.pptx');src=[p.read_bytes() for p in (a,b)]
    out=tmp_path/'assembled.pptx';result=run_request(REQUEST,sources=[a,b],destination=out);assert result['status']=='succeeded',result
    report=result['artifacts']['result_1']['metadata']['report'];slide=Presentation(out).slides[0]
    tables=[x for x in slide.shapes if x.has_table];assert [x.name for x in tables]==['panel-a.Measurements','panel-b.Measurements']
    names=[s.name for s in slide.shapes];assert names.index(tables[0].name)<names.index('panel-a.Delta')<names.index('panel-a')
    for old,new,rec in zip((a,b),tables,report['panels'],strict=True):
        sh=next(s for s in Presentation(old).slides[0].shapes if s.has_table)
        prev=sh.table;cur=new.table;info=rec['native_objects']['tables'][0];scale=rec['native_objects']['scale']
        assert info['rows']==2 and info['columns']==2 and not rec['native_objects']['drawings']
        assert digest(prev._tbl)==info['source_table_sha256'] and digest(cur._tbl)==info['resized_table_sha256']
        assert sum(c.width for c in cur.columns)==new.width and sum(r.height for r in cur.rows)==new.height
        assert abs(cur.columns[0].width-prev.columns[0].width*scale)<=1
        assert new.table.cell(0,1).margin_left==round(prev.cell(0,1).margin_left*scale)
        assert [c.text for c in cur.iter_cells()]==[c.text for c in prev.iter_cells()]
        assert cur.cell(1,1).fill.fore_color.rgb==prev.cell(1,1).fill.fore_color.rgb
    assert report['print_type_review']['status']=='not_measured_no_final_pdf'
    # Saving a later edit to one real table cell must not rewrite the chart
    # cache/workbook or the other native table.
    prs=Presentation(out);cell=next(s for s in prs.slides[0].shapes if s.name==tables[0].name).table.cell(1,1)
    cell.text_frame.paragraphs[0].runs[0].text='2.45';edited=tmp_path/'edited.pptx';prs.save(edited)
    check=[s for s in Presentation(edited).slides[0].shapes if s.has_table]
    assert [s.table.cell(1,1).text for s in check]==['2.45','0.63']
    with ZipFile(out) as z,ZipFile(edited) as e:
        resources=[k for k in z.namelist() if k.startswith(('ppt/charts/','ppt/embeddings/'))]
        assert len(resources)>=2 and all(z.read(k)==e.read(k) for k in resources)
    assert [p.read_bytes() for p in (a,b)]==src

@pytest.mark.parametrize('variant',['merge','link','rotate','auto-size','custom-style','nested'])
def test_outside_table_boundary_never_publishes(tmp_path,variant):
    a=donor(tmp_path/'a.pptx');b=donor(tmp_path/'b.pptx',variant=variant);out=tmp_path/'x.pptx'
    result=run_request(REQUEST,sources=[a,b],destination=out)
    assert result['status']=='failed' and not out.exists(),(variant,result)

def test_custom_registry_without_selected_style_override_still_rejected(tmp_path):
    a=donor(tmp_path/'a.pptx');b=donor(tmp_path/'b.pptx');c=tmp_path/'custom.pptx';out=tmp_path/'x.pptx'
    with ZipFile(b) as z:
        k='ppt/tableStyles.xml';r=ET.fromstring(z.read(k));ET.SubElement(r,A+'tblStyle',styleId=r.get('def'),styleName='different')
        rewrite(z,c,{k:ET.tostring(r)})
    result=run_request(REQUEST,sources=[a,c],destination=out)
    assert result['status']=='failed' and not out.exists()


def test_native_chart_on_a_different_donor_is_scaled_too(tmp_path):
    a=donor(tmp_path/'table.pptx');b=donor(tmp_path/'chart.pptx',chart=True)
    # Only panel a contains a table. Panel b's chart still needs physical
    # scaling; scaling only the table's own donor destroys the second plot.
    donor_b=Presentation(b);s=donor_b.slides[0];tbl=next(sh for sh in s.shapes if sh.has_table)
    tbl._element.getparent().remove(tbl._element);donor_b.save(b)
    out=tmp_path/'combo.pptx';r=run_request(REQUEST,sources=[a,b],destination=out);assert r['status']=='succeeded'
    rec=r['artifacts']['result_1']['metadata']['report']['panels'][1]
    ch=next(sh.chart for sh in Presentation(out).slides[0].shapes if sh.has_chart)
    assert 'tables' not in rec['native_objects'] and rec['charts'][0]['explicit_native_style_scale']==rec['native_objects']['scale']
    assert round(ch.font.size.pt,2)==round(12*rec['native_objects']['scale'],2)

def test_all_implicit_chart_paint_cannot_silently_hide_data_next_to_a_table(tmp_path):
    a=donor(tmp_path/'table.pptx');b=donor(tmp_path/'donor.pptx',chart=True);c=tmp_path/'implicit.pptx'
    with ZipFile(b) as z:
        name='ppt/charts/chart1.xml';xml=ET.fromstring(z.read(name))
        for node in xml.xpath('//*[@sz]'):del node.attrib['sz']
        rewrite(z,c,{name:ET.tostring(xml)})
    out=tmp_path/'unreadable.pptx';r=run_request(REQUEST,sources=[a,c],destination=out)
    assert r['status']=='failed' and not out.exists() and 'explicit base font' in str(r)
