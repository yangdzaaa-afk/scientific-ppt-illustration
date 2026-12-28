# SPDX-License-Identifier: MIT
"""Independent donors with colliding local names/rIds must stay independently editable."""
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import sys
from zipfile import ZipFile
import json
import pytest
from lxml import etree as E
from openpyxl import load_workbook
from pptx import Presentation
from pptx.chart.data import CategoryChartData, XyChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Mm,Pt
from pptx.dml.color import RGBColor

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from edit_native import read_inventory,set_semantic_metadata
from scientific_ppt import plan_request,run_request
from native_panel_grid import request_grid,requested_edit
from graphical_abstract import build
from native_panel_charts import _check_workbook
from office_zip import rewrite

Q='把这四个独立 PPT 科研图合成一页 2×2 文章 Figure，按顺序加 a–d 面板标签，保留原生图表和可编辑对象'
def donor(path,i,*,multislide=False,duplicate=False):
    p=Presentation();p.slide_width=Mm(90);p.slide_height=Mm(56);s=p.slides.add_slide(p.slide_layouts[6])
    title=s.shapes.add_textbox(Mm(3),Mm(2),Mm(70),Mm(8));title.name='species'
    for text,base in [('Cu',None),('2+',30000),(' / TiO',None),('2',-25000)]:
        r=title.text_frame.paragraphs[0].add_run();r.text=text;r.font.name='Arial';r.font.size=Pt(12)
        if base:r._r.get_or_add_rPr().set('baseline',str(base))
    group=[]
    for name,typ,x in [('support',MSO_SHAPE.RECTANGLE,4),('site',MSO_SHAPE.OVAL,7)]:
        a=s.shapes.add_shape(typ,Mm(x),Mm(15),Mm(14),Mm(13));a.name=name
        a.fill.solid();a.fill.fore_color.rgb=RGBColor.from_string('337766' if name=='site' else 'DDDDDB');group.append(a)
        set_semantic_metadata(a,{'id':name,'role':'diagram_component'})
    g=s.shapes.add_group_shape(group);g.name='native diagram'
    if duplicate:
        a=s.shapes.add_shape(MSO_SHAPE.OVAL,Mm(4),Mm(35),Mm(11),Mm(12));a.name='site';a.fill.solid();a.fill.fore_color.rgb=RGBColor.from_string('337766')
    if i==2:
        d=XyChartData()
        for j,n in enumerate(('Yield','Control')):
            series=d.add_series(n)
            for k in range(4):series.add_data_point(.15+.2*k,2+k*3+i+j)
        typ=XL_CHART_TYPE.XY_SCATTER_LINES
    else:
        d=CategoryChartData();d.categories=['0','1','2','3']
        for j,n in enumerate(('Yield','Control')):d.add_series(n,[2+i+j,5+2*i+j,3+i+j,8+4*i+j])
        typ=XL_CHART_TYPE.COLUMN_CLUSTERED if i==1 else XL_CHART_TYPE.LINE_MARKERS
    c=s.shapes.add_chart(typ,Mm(24),Mm(11),Mm(61),Mm(41),d);c.name='yield'
    # A scientific overlay after the chart catches any z-order loss.
    overlay=s.shapes.add_textbox(Mm(74),Mm(10),Mm(12),Mm(4));overlay.name='condition';overlay.text='dry';overlay.text_frame.paragraphs[0].runs[0].font.size=Pt(6)
    if multislide:p.slides.add_slide(p.slide_layouts[6])
    p.save(path);return path

def _wb(shape):return shape.chart.part.chart_workbook.xlsx_part.blob
def _series(shape):return [E.tostring(v,method='c14n',exclusive=True) for v in shape.chart.part._element.xpath('.//c:ser')]

def test_natural_2x2_and_single_panel_edit_preserve_sources_chart_workbooks_and_other_panels(tmp_path):
    paths=[donor(tmp_path/f'{i}.pptx',i) for i in range(4)];before=[p.read_bytes() for p in paths]
    out=tmp_path/'fig.pptx'
    st=run_request(Q,sources=paths,destination=out);assert st['status']=='succeeded',st
    assert plan_request(Q,sources=paths)['route']['source_context']=='native_panel_grid'
    rep=st['artifacts']['result_1']['metadata']['report']
    assert rep['grid']==[2,2] and rep['delivery_mode']=='Native'
    assert all(p['charts'][0]['series_cache_unchanged'] for p in rep['panels'])
    prs=Presentation(out);assert len(prs.slides)==1
    slide=prs.slides[0];sh=list(slide.shapes)
    charts=[s for s in sh if s.has_chart];assert len(charts)==4
    assert len({str(c.chart.part.partname) for c in charts})==len({str(c.chart.part.chart_workbook.xlsx_part.partname) for c in charts})==4
    for i,(f,c) in enumerate(zip(paths,charts,strict=True)):
        a=chr(97+i);o=next(s for s in Presentation(f).slides[0].shapes if s.has_chart)
        assert c.name=='panel-'+a+'.yield' and _wb(c)==_wb(o) and _series(c)==_series(o)
        assert c.chart.chart_type==o.chart.chart_type
        ws=load_workbook(BytesIO(_wb(c)),read_only=True,data_only=False);assert ws.active['B2'].value is not None;ws.close()
        ix=sh.index(c);assert sh[ix-1].name=='panel-'+a and sh[ix+1].name=='panel-'+a+'.2'
        assert sh[ix+1].shapes[0].name=='condition'
        title=sh[ix-1].shapes[0]
        assert title.text=='Cu2+ / TiO2' and title._element.xpath('.//a:rPr/@baseline')==['30000','-25000']
        assert next(s for s in sh if s.name=='panel-'+a+'_label').text==a
        box,lab=rep['panels'][i]['art_box_mm'],rep['panels'][i]['label_box_mm']
        assert lab[1]+lab[3]<=box[1]+.001
    orig=out.read_bytes();dst=tmp_path/'edited.pptx'
    result=run_request('把面板 b 中名为“site”的形状填充改为 #CC7722',sources=[out],destination=dst)
    assert result['status']=='succeeded',result
    b=Presentation(dst).slides[0];changed=[]
    for old,new in zip(sh,b.shapes,strict=True):
        if old._element.xml!=new._element.xml:changed.append(old.name)
        if old.has_chart:assert _wb(old)==_wb(new) and _series(old)==_series(new)
    assert changed==['panel-b']
    old_sites=[r for r in read_inventory(out)['slides'][0]['shapes'] if r['name']=='site']
    new_sites=[r for r in read_inventory(dst)['slides'][0]['shapes'] if r['name']=='site']
    assert [r['fill']['rgb'] for r in old_sites]==['337766']*4
    assert [r['fill']['rgb'] for r in new_sites]==['337766','CC7722','337766','337766']
    with ZipFile(out) as a,ZipFile(dst) as z:
        for k in a.namelist():
            if k.startswith(('ppt/charts/','ppt/embeddings/')):assert a.read(k)==z.read(k)
    assert [p.read_bytes() for p in paths]==before and out.read_bytes()==orig


def test_conflicting_grid_or_ambiguous_panel_target_does_not_write(tmp_path):
    paths=[donor(tmp_path/f'{i}.pptx',i,duplicate=i==0) for i in range(4)]
    mismatch=tmp_path/'mismatch.pptx'
    assert run_request(Q,sources=paths[:-1],destination=mismatch)['status']=='needs_input' and not mismatch.exists()
    assert request_grid('不要合并这些图，只检查这张2×2论文图',paths) is None
    assert request_grid('检查四个PPT能否合并成一页2×2论文Figure，不要生成文件',paths) is None
    assert request_grid('比较两份2×2论文图的排版差异',paths) is None
    for text in (Q+'，图宽为 85 mm，图宽为 180 mm',Q+'，并修改数据'):
        refused=tmp_path/'refused.pptx'
        assert run_request(text,sources=paths,destination=refused)['status']=='needs_input' and not refused.exists()
    narrow=tmp_path/'single-column.pptx'
    r=run_request(Q+'，图宽为 8.5 cm',sources=paths,destination=narrow)
    assert r['status']=='succeeded',r
    assert abs(Presentation(narrow).slide_width/36000-85)<.01
    p=tmp_path/'grid.pptx';assert run_request(Q,sources=paths,destination=p)['status']=='succeeded'
    q=tmp_path/'wrong.pptx'
    for txt in ('把面板 a 中名为“site”的形状填充改为 #CC8833','把面板 d 中名为“不存在”的形状填充改为 #CC8833'):
        assert run_request(txt,sources=[p],destination=q)['status']=='needs_input' and not q.exists()
    assert requested_edit('请不要把面板 a 中名为“site”的形状填充改为 #CC8833') is None
    multi=donor(tmp_path/'multi.pptx',0,multislide=True)
    assert run_request(Q,sources=[multi,*paths[1:]],destination=tmp_path/'unspecified.pptx')['status']=='failed'
    assert not (tmp_path/'unspecified.pptx').exists()


def test_manually_reviewed_native_chart_import_and_external_workbook_refusal(tmp_path):
    d=donor(tmp_path/'first.pptx',0)
    cfg=tmp_path/'panels.json';cfg.write_text(json.dumps({'panels':[{'id':'demo','kind':'native','source':d.name}],
                                                          'layout':{'mode':'grid','columns':1}}))
    out=tmp_path/'native-chart.pptx';report=build(cfg,out)
    assert report['delivery_mode']=='Native'
    o=next(s for s in Presentation(d).slides[0].shapes if s.has_chart)
    c=next(s for s in Presentation(out).slides[0].shapes if s.has_chart)
    assert _wb(c)==_wb(o)
    with ZipFile(d) as z:
        rels='ppt/charts/_rels/chart1.xml.rels';x=E.fromstring(z.read(rels));x[0].set('TargetMode','External')
        x[0].set('Target','https://example.invalid/labdata.xlsx')
        rewrite(z,tmp_path/'linked.pptx',{rels:E.tostring(x)})
    other=json.loads(cfg.read_text());other['panels'][0]['source']='linked.pptx';cfg.write_text(json.dumps(other))
    with pytest.raises(ValueError,match='internal editable XLSX'):build(cfg,tmp_path/'linked-out.pptx')
    assert not (tmp_path/'linked-out.pptx').exists()


def test_workbook_rejects_hidden_unplotted_extra_and_formula_content(tmp_path):
    src=donor(tmp_path/'a.pptx',0);o=next(s for s in Presentation(src).slides[0].shapes if s.has_chart)
    formulas=[v.text for v in o.chart.part._element.xpath('.//c:f')];blob=_wb(o)
    _check_workbook(blob,formulas)
    for mutate in (lambda b:b.create_sheet('additional'),lambda b:b.active.__setitem__('Z80','outside chart'),
                   lambda b:setattr(b.active.row_dimensions[3],'hidden',True),lambda b:b.active.__setitem__('B2','=SUM(B3:B5)')):
        book=load_workbook(BytesIO(blob));mutate(book);buff=BytesIO();book.save(buff);book.close()
        with pytest.raises(ValueError):_check_workbook(buff.getvalue(),formulas)


def test_native_chart_opaque_style_part_and_workbook_with_nondefault_rids_are_retained(tmp_path):
    from pptx.opc.package import Part
    from pptx.opc.packuri import PackURI
    src=donor(tmp_path/'src.pptx',0);prs=Presentation(src);c=next(s.chart for s in prs.slides[0].shapes if s.has_chart)
    rel='http://schemas.microsoft.com/office/2011/relationships/chartColorStyle'
    st=b'<cs:colorStyle xmlns:cs="http://schemas.microsoft.com/office/drawing/2012/chartStyle" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" meth="cycle" id="10"><a:srgbClr val="A26353"/><a:srgbClr val="397A86"/></cs:colorStyle>'
    c.part.relate_to(Part(PackURI('/ppt/charts/colors1.xml'),'application/vnd.ms-office.chartcolorstyle+xml',prs.part.package,st),rel)
    p=tmp_path/'styled.pptx';prs.save(p)
    cfg=tmp_path/'plan.json';cfg.write_text(json.dumps({'panels':[{'id':'a','source':p.name,'kind':'native'}],'layout':{'mode':'grid','columns':1}}))
    out=tmp_path/'assembled.pptx';build(cfg,out)
    sh=next(s for s in Presentation(out).slides[0].shapes if s.has_chart)
    matched=sh.chart.part.part_related_by(rel)
    assert matched.blob==st and _wb(sh)==c.part.chart_workbook.xlsx_part.blob


def test_unsupported_native_chart_theme_does_not_silently_recolour_series(tmp_path):
    f=donor(tmp_path/'source.pptx',0)
    with ZipFile(f) as z:
        key='ppt/theme/theme1.xml';tree=E.fromstring(z.read(key))
        accent=tree.find('.//{http://schemas.openxmlformats.org/drawingml/2006/main}accent1')[0];accent.set('val','117766')
        diff=tmp_path/'different.pptx';rewrite(z,diff,{key:E.tostring(tree)})
    cfg=tmp_path/'plan.json';cfg.write_text(json.dumps({'panels':[{'id':'a','source':diff.name,'kind':'native'}],'layout':{'mode':'grid','columns':1}}))
    with pytest.raises(ValueError,match='theme'):build(cfg,tmp_path/'wrong.pptx')
    assert not (tmp_path/'wrong.pptx').exists()


def test_route_preserves_a_shared_nondefault_theme_without_importing_donor_masters_or_notes(tmp_path):
    from pptx.opc.constants import RELATIONSHIP_TYPE as RT
    paths=[]
    for i in range(2):
        raw=donor(tmp_path/f'raw-{i}.pptx',i);d=tmp_path/f'theme-{i}.pptx'
        with ZipFile(raw) as z:
            key='ppt/theme/theme1.xml';tree=E.fromstring(z.read(key));accent=tree.find('.//{http://schemas.openxmlformats.org/drawingml/2006/main}accent1')[0]
            accent.set('val','338899');rewrite(z,d,{key:E.tostring(tree)})
        paths.append(d)
    out=tmp_path/'custom.pptx';s=run_request('把两个 PPT 合成一页 1×2 论文 Figure',sources=paths,destination=out)
    assert s['status']=='succeeded',s
    deck=Presentation(out)
    t=deck.slide_master.part.part_related_by(RT.THEME)
    assert E.fromstring(t.blob).find('.//{http://schemas.openxmlformats.org/drawingml/2006/main}accent1')[0].get('val')=='338899'
    mixed=tmp_path/'mixed.pptx'
    assert run_request('把两个 PPT 合成一页 1×2 论文 Figure',sources=[paths[0],tmp_path/'raw-1.pptx'],destination=mixed)['status']=='failed'
    assert not mixed.exists()


def test_rendered_local_revision_changes_only_target_panel(tmp_path):
    import shutil,subprocess
    lo=shutil.which('soffice') or shutil.which('libreoffice')
    if not lo:pytest.skip('LibreOffice unavailable')
    np=pytest.importorskip('numpy');fitz=pytest.importorskip('fitz')
    paths=[donor(tmp_path/f'{i}.pptx',i) for i in range(4)]
    a,b=tmp_path/'grid.pptx',tmp_path/'edit.pptx'
    state=run_request(Q,sources=paths,destination=a);assert state['status']=='succeeded'
    assert run_request('把面板 b 中名为“site”的形状填充改成 #CC7722',sources=[a],destination=b)['status']=='succeeded'
    subprocess.run([lo,'-env:UserInstallation='+(tmp_path/'profile').as_uri(),'--headless','--convert-to','pdf',
                    '--outdir',str(tmp_path),str(a),str(b)],capture_output=True,check=True,timeout=90)
    def pixels(file):
        with fitz.open(file.with_suffix('.pdf')) as pdf:
            assert len(pdf)==1
            page=pdf[0];pix=page.get_pixmap(matrix=fitz.Matrix(1.5,1.5),alpha=False)
            assert all(any(s.strip()==v for s in page.get_text().splitlines()) for v in 'abcd')
            return np.frombuffer(pix.samples,np.uint8).reshape(pix.height,pix.width,3).astype(int)
    old,new=pixels(a),pixels(b);delta=abs(old-new).max(axis=2)>2;yy,xx=np.where(delta)
    assert delta.sum()>100 and xx.min()>old.shape[1]//2 and yy.max()<old.shape[0]//2


@pytest.mark.parametrize('dims,hint,order',[
    ('1×2','从左到右依次为',[1,0]),('3×1','从上到下依次为',[2,0,1]),('2×2','按行阅读顺序为',[2,0,3,1])
])
def test_explicit_donor_filenames_override_attachment_order(tmp_path,dims,hint,order):
    paths=[donor(tmp_path/f'source-{i}.pptx',i)for i in range(len(order))]
    names=[paths[i].name for i in order]
    request=f'把附件组装成{dims}论文Figure，图宽为180 mm，{hint}'+ '、'.join('“'+n+'”' for n in names)
    brief=plan_request(request,sources=paths)['source_binding']
    assert brief['state']=='bound_not_executed' and brief['parameters']['source_filename_order']==names
    snap=[sha256(p.read_bytes()).hexdigest() for p in paths];dst=tmp_path/'published.pptx'
    state=run_request(request,sources=paths,destination=dst)
    assert state['status']=='succeeded';rep=state['artifacts']['result_1']['metadata']['report']
    assert [r['source']for r in rep['panels']]==names and rep['panel_order']=='explicit filename order, row major'
    charts=[s for s in Presentation(dst).slides[0].shapes if s.has_chart]
    for j,idx in enumerate(order):
        src=next(s for s in Presentation(paths[idx]).slides[0].shapes if s.has_chart)
        assert _wb(src)==_wb(charts[j]) and _series(src)==_series(charts[j])
        assert rep['panels'][j]['source_sha256']==snap[idx]
    assert [sha256(p.read_bytes()).hexdigest() for p in paths]==snap


@pytest.mark.parametrize('phrase',[
    '从左到右依次为“b.pptx”','从左到右依次为“b.pptx”、“b.pptx”','从左到右依次为“c.pptx”、“a.pptx”',
    '从左到右依次为“b.pptx”、“a.pptx”、“extra.pptx”','从上到下依次为“b.pptx”、“a.pptx”',
    '从左到右为 b.pptx，a.pptx','按附件顺序，从左到右依次为“b.pptx”、“a.pptx”',
    '从左到右依次为机制图、曲线图','从右到左依次为“b.pptx”、“a.pptx”','按行阅读顺序为“b.pptx”、“a.pptx”，并且再次反序',
    'left to right: "b.pptx", "a.pptx"','左边放“b.pptx”，右边放“a.pptx”','用“b.pptx”、“a.pptx”按这个顺序'])
def test_unverified_order_never_falls_back_to_attachment_order(tmp_path,phrase):
    paths=[donor(tmp_path/'a.pptx',0),donor(tmp_path/'b.pptx',1)];dst=tmp_path/'none.pptx'
    q='把两份单页PPT组装成1×2论文Figure，'+phrase
    assert request_grid(q,paths).get('missing')
    assert run_request(q,sources=paths,destination=dst)['status']!='succeeded' and not dst.exists()


def test_identical_basename_is_not_a_binding_and_default_order_stays_unchanged(tmp_path):
    a=tmp_path/'one';b=tmp_path/'two';a.mkdir();b.mkdir();paths=[donor(a/'same.pptx',0),donor(b/'same.pptx',1)]
    q='把两份单页PPT组装成1×2论文Figure，';out=tmp_path/'default.pptx'
    assert run_request(q+'从左到右依次为“same.pptx”、“same.pptx”',sources=paths,destination=out)['status']!='succeeded'
    st=run_request(q+'按附件顺序',sources=paths,destination=out);assert st['status']=='succeeded'
    charts=[s for s in Presentation(out).slides[0].shapes if s.has_chart]
    assert [_wb(s)for s in charts]==[_wb(next(s for s in Presentation(p).slides[0].shapes if s.has_chart))for p in paths]
    assert 'missing' not in request_grid('请把附件从左到右排成1×2论文Figure',paths)


def test_single_panel_fill_with_preservation_clause_keeps_the_other_content(tmp_path):
    paths=[donor(tmp_path/f'{i}.pptx',i) for i in range(4)]
    plate=tmp_path/'composed.pptx'
    assert run_request(Q,sources=paths,destination=plate)['status']=='succeeded'
    before=plate.read_bytes()
    lead='把面板 b 中名为“site”的形状填充改成 #A83F63'
    req=lead+'，其他面板、元素位置和图表数据保持不变。'
    out=tmp_path/'marked.pptx'
    assert run_request(req,sources=[plate],destination=out)['status']=='succeeded'
    with ZipFile(plate) as z, ZipFile(out) as e:
        key='ppt/slides/slide1.xml';assert set(z.namelist())==set(e.namelist())
        assert [k for k in z.namelist() if z.read(k)!=e.read(k)]==[key]
        orig,changed=map(E.fromstring,(z.read(key),e.read(key)))
        xp="//*[local-name()='grpSp'][./*[local-name()='nvGrpSpPr']/*[local-name()='cNvPr']/@name='panel-b']//*[local-name()='sp'][./*[local-name()='nvSpPr']/*[local-name()='cNvPr']/@name='site']/*[local-name()='spPr']/*[local-name()='solidFill']/*[local-name()='srgbClr']"
        old,=orig.xpath(xp);new,=changed.xpath(xp);assert new.get('val')=='A83F63'
        new.set('val',old.get('val'));assert E.tostring(orig,method='c14n')==E.tostring(changed,method='c14n')
    # A protection clause must not erase a conflict or authorize additional explicit operations.
    for tail in ('；图表数据保持不变；再把面板c换色','，填充颜色和数据不变','，把图表数据改为零','，其余面板均不变。另移动b'):
        assert requested_edit(lead+tail) is None
    refused=tmp_path/'override.pptx'
    assert run_request(req,sources=[plate],destination=refused,operations=[{'slide':1,'shape_id':2,'fill_rgb':'000000'}])['status']!='succeeded'
    assert plate.read_bytes()==before and not refused.exists()
