# SPDX-License-Identifier: MIT
"""Chart data/source parts belong to a native frame, not any similarly named ZIP part."""
import json,posixpath,shutil,sys
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile,ZIP_DEFLATED,ZIP_STORED
from lxml import etree as E
from docx import Document
from PIL import Image
from pptx import Presentation
from pptx.chart.data import CategoryChartData,XyChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.util import Inches
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from native_panel_charts import C,R
from presentation_compare import compare
from paper_series import register,audit,step
from scientific_ppt import main

def save(p,doc):p.write_text(json.dumps(doc));return p

def deck(p,scatter=False):
    ppt=Presentation();s=ppt.slides.add_slide(ppt.slide_layouts[6]);s.name='Figure 1'
    for idx,name in enumerate(['Response','Control']):
        if scatter:
            d=XyChartData();series=d.add_series(name);series.add_data_point(0,10);series.add_data_point(2,20);typ=XL_CHART_TYPE.XY_SCATTER
        else:d=CategoryChartData();d.categories=['A','B'];d.add_series(name,(10,20));typ=XL_CHART_TYPE.LINE
        f=s.shapes.add_chart(typ,Inches(3*idx),Inches(1),Inches(3),Inches(2),d);f.name=name
    lab=s.shapes.add_textbox(0,0,Inches(2),Inches(1));lab.name='Mark';lab.text='(a) Response';ppt.save(p)


def zipbytes(parts,compression=ZIP_DEFLATED):
    out=BytesIO()
    with ZipFile(out,'w',compression=compression) as z:
        for k,v in parts.items():z.writestr(k,v)
    return out.getvalue()


def alter(p,q,mode,n=1):
    with ZipFile(p) as z:m={k:z.read(k) for k in z.namelist()}
    cp=f'ppt/charts/chart{n}.xml';rp=f'ppt/charts/_rels/chart{n}.xml.rels';r=E.fromstring(m[rp])
    root=E.fromstring(m[cp]);extern=root.find(C+'externalData');rel=next(x for x in r if x.get('Id')==extern.get(R+'id'))
    b=posixpath.normpath(posixpath.join('ppt/charts',rel.get('Target')))
    if mode=='cache':
        ser=next(root.iter(C+'ser'));v=ser.find(C+'val')
        if v is None:v=ser.find(C+'yVal')
        list(v.iter(C+'pt'))[-1].find(C+'v').text='58';m[cp]=E.tostring(root)
    elif mode=='definition':
        s=E.Element(C+'style',val='6');root.insert(0,s);m[cp]=E.tostring(root)
    elif mode in ('workbook','rewrap'):
        with ZipFile(BytesIO(m[b])) as z:rows={k:z.read(k) for k in reversed(z.namelist())}
        if mode=='workbook':
            k='xl/worksheets/sheet1.xml';ws=E.fromstring(rows[k]);cell=next(v for v in ws.iter('{*}c') if v.get('r')=='B3')
            cell.find('{*}v').text='58';rows[k]=E.tostring(ws)
        m[b]=zipbytes(rows,ZIP_STORED)
    elif mode=='rebind':
        rel.set('Target','../embeddings/alternative.xlsx');m['ppt/embeddings/alternative.xlsx']=m[b];m[rp]=E.tostring(r)
    elif mode=='external':
        rel.set('TargetMode','External');rel.set('Target','https://example.invalid/not-to-read.xlsx');m[rp]=E.tostring(r)
    elif mode=='missing':del m[b]
    elif mode=='cache-only':
        root.remove(extern);m[cp]=E.tostring(root);r.remove(rel);m[rp]=E.tostring(r)
    elif mode=='orphan':m['ppt/embeddings/not-this-chart.xlsx']=b'unused'
    q.write_bytes(zipbytes(m))


@pytest.mark.parametrize('mode,parts',[
    ('workbook',['workbook']),('cache',['definition','series_data']),('definition',['definition']),('rewrap',[]),
    ('orphan',[]),('rebind',['part_binding']),('external',['source_state']),('missing',['source_state']),('cache-only',['definition','source_state'])])
@pytest.mark.parametrize('scatter',[False,True])
def test_classic_frame_binding_classifies_only_observed_parts(tmp_path,mode,parts,scatter):
    a=tmp_path/'old.pptx';b=tmp_path/'new.pptx';deck(a,scatter);alter(a,b,mode)
    r=compare(a,b);rows=r['native_chart_changes'];assert [i['components'] for i in rows]==([parts] if parts else [])
    if rows:assert (rows[0]['slide_id'],rows[0]['shape_id'],rows[0]['after']['name'])==(256,2,'Response')
    unresolved=r['unverified_native_chart_sources']
    assert bool(unresolved)==(mode in ('external','missing'))
    if unresolved:assert 'example.invalid' not in repr(unresolved) and 'workbook' not in rows[0]['components']
    assert not r['slide_changes'] and not r['media_changes']


def registration(tmp):
    src=tmp/'source.pptx';deck(src);png=tmp/'pic.png';Image.new('RGB',(40,20),'teal').save(png)
    docs={}
    for role in ('main','si'):
        f=tmp/(role+'.docx');d=Document();d.add_paragraph('Source for '+role);d.add_picture(str(png))._inline.docPr.set('name','Pinned');d.save(f)
        docs[f.name]={'role':role,'source':f.name,'image':{'name':'Pinned'}}
    reg=tmp/'series.json'
    register(save(tmp/'recipe.json',{'base':src.name,'slide':1,'panels':{'exp':{'name':'Response','label':'Mark'}},'documents':docs}),reg)
    bind=save(tmp/'bind.json',{'sources':{'obs':png.name},'objects':{'experiment':{'inputs':['obs']}},
                              'documents':{k:{'source':k} for k in docs}})
    return src,reg,bind


def test_real_audit_includes_stable_panel_and_frozen_word_consumers_no_auto_change(tmp_path,capsys):
    src,reg,bind=registration(tmp_path);backup=tmp_path/'old.pptx';shutil.copy(src,backup);alter(backup,src,'workbook')
    req=save(tmp_path/'req.json',{'series':reg.name,'bindings':bind.name,'word':{'before':'main.docx','after':'main.docx'},
                                 'ppt':{'before':backup.name,'after':src.name}})
    untouched={p:p.read_bytes() for p in (reg,src,tmp_path/'main.docx',tmp_path/'si.docx')}
    main(['--request','合并系列绑定、Word 版本和 PPT 版本的论文级审计','--source',str(req),'--execute','--brief'])
    b=json.loads(capsys.readouterr().out);r=b['result']['metadata']['report'];assert not b['result']['metadata']['host_started']
    s=next(v for v in r['checks']['series']['detected'] if v['field']=='native_chart_source_changed')
    assert r['status']=='review_required' and (s['panel'],s['shape_id'],s['components'])==('exp',2,['workbook'])
    assert {x['role'] for x in s['registered_word_images_for_review']}=={'main','si'}
    assert all(x['matches_registered_image'] for x in s['registered_word_images_for_review'])
    assert all(p.read_bytes()==v for p,v in untouched.items())
    # The existing unsafe-source gate must not begin a render or adopt new
    # chart data as though the prior registration covered it.
    with pytest.raises(ValueError,match='native_chart_source_changed'):step(reg,save(tmp_path/'changes.json',{}),tmp_path/'candidate')
    assert not (tmp_path/'candidate').exists()


def test_old_registration_without_chart_evidence_is_not_backfilled(tmp_path):
    src,reg,bind=registration(tmp_path);m=json.loads(reg.read_bytes());m['panels']['exp'].pop('native_chart_source');save(reg,m)
    assert not audit(reg,bind)['review']
    other=tmp_path/'new.pptx';alter(src,other,'cache');shutil.copy(other,src)
    r=audit(reg,bind)
    assert any(v['field']=='native_chart_baseline_unavailable' for v in r['review'])
    assert not any(v['field']=='native_chart_source_changed' for v in r['review'])
    assert 'native_chart_source' not in json.loads(reg.read_bytes())['panels']['exp']

@pytest.mark.parametrize('mode',['chart-path','chart-style','additional-relationship','wrong-workbook-type','legacy-source'])
def test_actual_owner_part_and_declared_style_not_filename_or_visual_guess(tmp_path,mode):
    a=tmp_path/'a.pptx';b=tmp_path/'b.pptx';deck(a)
    with ZipFile(a) as z:m={k:z.read(k) for k in z.namelist()}
    cp='ppt/charts/chart1.xml';rp='ppt/charts/_rels/chart1.xml.rels';ct=E.fromstring(m['[Content_Types].xml'])
    if mode=='chart-path':
        m['ppt/research/panel.xml']=m.pop(cp);m['ppt/research/_rels/panel.xml.rels']=m.pop(rp)
        rels='ppt/slides/_rels/slide1.xml.rels';r=E.fromstring(m[rels])
        next(n for n in r if n.get('Target')=='../charts/chart1.xml').set('Target','../research/panel.xml');m[rels]=E.tostring(r)
        next(n for n in ct if n.get('PartName')=='/'+cp).set('PartName','/ppt/research/panel.xml')
    elif mode in ('chart-style','additional-relationship'):
        root=E.fromstring(m[rp]);tag=root[0].tag
        if mode=='chart-style':
            E.SubElement(root,tag,Id='extra',Type='http://schemas.microsoft.com/office/2011/relationships/chartStyle',Target='style42.xml')
            E.SubElement(ct,ct.tag.replace('Types','Override'),PartName='/ppt/charts/style42.xml',ContentType='application/vnd.ms-office.chartstyle+xml')
            m['ppt/charts/style42.xml']=b'<cs:chartStyle xmlns:cs="http://schemas.microsoft.com/office/drawing/2012/chartStyle" id="42"/>'
        else:
            E.SubElement(root,tag,Id='extra',Type='http://schemas.openxmlformats.org/officeDocument/2006/relationships/chartUserShapes',Target='drawings.xml')
            m['ppt/charts/drawings.xml']=b'<drawing/>'
        m[rp]=E.tostring(root)
    elif mode=='wrong-workbook-type':
        next(n for n in ct if n.get('Extension')=='xlsx').set('ContentType','application/octet-stream')
    else:
        root=E.fromstring(m[rp]);book=posixpath.normpath(posixpath.join('ppt/charts',root[0].get('Target')))
        m[book]=b'This is not an XLSX ZIP.'
    m['[Content_Types].xml']=E.tostring(ct);b.write_bytes(zipbytes(m))
    row=compare(a,b)['native_chart_changes'][0];fact=row['after']['source']
    if mode=='chart-path':assert row['components']==['part_binding'] and fact['chart_part']=='ppt/research/panel.xml'
    elif mode=='chart-style':assert row['components']==['style_resources'] and 'chartStyle' in fact['style_resources']
    else:assert fact['state']=='unverified' and 'workbook' not in row['components']


def test_source_register_and_inspection_stop_when_native_chart_file_changes_mid_observation(tmp_path,monkeypatch):
    import paper_series
    src,reg,bind=registration(tmp_path);original=paper_series._snapshot
    def changed(*args,**kwargs):
        result=original(*args,**kwargs)
        src.write_bytes(src.read_bytes()+b'changed after snapshot')
        return result
    monkeypatch.setattr(paper_series,'_snapshot',changed)
    with pytest.raises(ValueError,match='changed during native chart inspection'):audit(reg,bind)
    fresh=tmp_path/'another-series.json'
    with pytest.raises(ValueError,match='changed during native chart registration'):register(tmp_path/'recipe.json',fresh)
    assert not fresh.exists()
