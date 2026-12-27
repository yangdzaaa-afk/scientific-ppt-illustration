# SPDX-License-Identifier: MIT
"""Synthetic calibrated fixtures only; independent public SEM specimens are not vendored."""
import json
from hashlib import sha256
from pathlib import Path
from io import BytesIO
from zipfile import ZipFile
import pytest,sys
from PIL import Image,ImageDraw,TiffImagePlugin
from lxml import etree as E
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from scientific_ppt import run_request
from raw_micrograph import raw_plan,checks
from edit_native import read_inventory,patch_pptx

Q='将显微原图保留为图片，添加 50 nm 比例尺和 ROI [53,23,55,47] 区域框与局部放大图，生成 PPT'

def raster(folder,name='known',scale=2.,*,tag=True,store=(167,111),state='calibrated',field_scale=None,pitch=None):
    size=(167,111);img=Image.new('L',size,196);d=ImageDraw.Draw(img)
    d.rectangle([41,33,64,55],fill=35);d.ellipse([88,42,103,57],fill=62)
    if not tag:
        out=folder/(name+'.png');img.save(out,dpi=(300,300));return out
    f=field_scale or scale
    desc='\n'.join(['DP_PIXEL_SIZE','Pix Size state = '+state,'DP_IMAGE_STORE',f'Store resolution = {store[0]} * {store[1]}',
                   'AP_PIXEL_SIZE',f'Pixel Size = {pitch or scale} nm','AP_WIDTH',f'Width = {f*size[0]} nm','AP_HEIGHT',f'Height = {f*size[1]} nm'])
    info=TiffImagePlugin.ImageFileDirectory_v2();info[34118]=desc
    out=folder/(name+'.tif');img.save(out,tiffinfo=info,dpi=(300,300));return out


def test_real_entry_raw_hash_crop_physical_lengths_and_one_bar_revision(tmp_path):
    p=raster(tmp_path);orig=p.read_bytes();out=tmp_path/'bundle'
    state=run_request(Q,sources=[p],destination=out);assert state['status']=='succeeded',state
    artifact=state['artifacts']['result_1'];assert Path(artifact['path']).name=='microscopy.pptx'
    assert artifact['metadata']['completion_claim']=='source_bound_hybrid_micrograph_review_pending'
    report=json.loads((out/'measurements.json').read_text());assert report['delivery_mode']=='Hybrid'
    assert report['source_sha256']==sha256(orig).hexdigest() and report['particle_count'] is None and report['segmentation']=='not_run'
    assert report['calibration']['step_nm']==2. and report['calibration']['tiff_tag']==34118
    assert len(report['scale_checks'])==2 and all(not r['issues'] for r in report['scale_checks'])
    assert abs(report['scale_checks'][0]['observed_length']-50)<.001
    deck=out/'microscopy.pptx';before=deck.read_bytes()
    with ZipFile(deck) as z:
        names=[n for n in z.namelist() if n.startswith('ppt/media/')]
        assert len(names)==1;data=z.read(names[0])
        assert sha256(data).hexdigest()==report['display_sha256'] and b'DP_PIXEL_SIZE' not in data
        with Image.open(p) as a,Image.open(BytesIO(data)) as b:assert a.convert('RGB').tobytes()==b.convert('RGB').tobytes()
    edited=tmp_path/'edited.pptx';st=run_request('把显微图总览的比例尺改为 25 nm',sources=[deck],destination=edited)
    assert st['status']=='succeeded',st
    vv=checks(edited)['panels'];assert abs(vv[0]['observed_length']-25)<.001 and vv[1]==report['scale_checks'][1]
    with ZipFile(deck) as a,ZipFile(edited) as b:
        assert [n for n in a.namelist() if a.read(n)!=b.read(n)]==['ppt/slides/slide1.xml']
        ns={'p':'http://schemas.openxmlformats.org/presentationml/2006/main','a':'http://schemas.openxmlformats.org/drawingml/2006/main'}
        aa=E.fromstring(a.read('ppt/slides/slide1.xml'));bb=E.fromstring(b.read('ppt/slides/slide1.xml'))
        for pics in zip(aa.findall('.//p:pic',ns),bb.findall('.//p:pic',ns),strict=True):assert E.tostring(pics[0])==E.tostring(pics[1])
        ab=aa.findall('.//p:sp',ns);cd=bb.findall('.//p:sp',ns)
        changed=[x.find('p:nvSpPr/p:cNvPr',ns).get('name') for x,y in zip(ab,cd,strict=True) if E.tostring(x)!=E.tostring(y)]
        assert changed==['Calibrated bar','Calibration']
    assert p.read_bytes()==orig and deck.read_bytes()==before


def test_no_dpi_scale_guess_no_flattened_native_claim_no_unrequested_count(tmp_path):
    p=raster(tmp_path,tag=False)
    for i,request in enumerate((Q,'将显微原图完全重绘为原生形状并生成比例尺','保留显微原图，自动分割并统计颗粒，添加50 nm比例尺',
                                '保留显微原图，圈出颗粒和局部放大图，添加比例尺','只检查显微图的比例尺，不改图')):
        out=tmp_path/f'no-{i}';s=run_request(request,sources=[p],destination=out);assert s['status']!='succeeded' and not out.exists()
    src_hash=sha256(p.read_bytes()).hexdigest();side=tmp_path/'calibration.json'
    side.write_text(json.dumps({'source_sha256':src_hash,'calibration_source':'synthetic ruler, independently specified',
                                'pixel_size':.002,'unit':'µm'}))
    st=run_request(Q,sources=[p,side],destination=tmp_path/'known');assert st['status']=='succeeded'
    bare=raw_plan('保留显微原图，1 px = 2 nm，添加 50 nm 比例尺',p)
    assert bare['calibration']['kind']=='explicit_request' and bare['calibration']['step_nm']==2
    no=raw_plan('保留显微原图，只做 ROI [3,3,100,60]，不要比例尺',p)
    assert no['calibration'] is None and not no['bar_requested']
    side.write_text(json.dumps({'source_sha256':'0'*64,'calibration_source':'a','pixel_size':.002,'unit':'µm'}))
    result=run_request(Q,sources=[p,side],destination=tmp_path/'wrong');assert result['status']=='needs_input' and not (tmp_path/'wrong').exists()


def test_inconsistent_instrument_dimensions_axes_state_and_ambiguous_pitches_do_not_publish(tmp_path):
    for i,opts in enumerate(({'store':(160,120)},{'state':'uncalibrated'},{'field_scale':5.})):
        p=raster(tmp_path,name=f'bad{i}',**opts);out=tmp_path/f'no{i}';s=run_request(Q,sources=[p],destination=out)
        assert s['status']=='needs_input' and not out.exists()
    good=raster(tmp_path,'positive')
    for i,text in enumerate((Q+'，每像素 3 nm',Q+'，ROI [2,4,6,8]',Q.replace('53,23,55,47','155,23,55,47'))):
        out=tmp_path/f'bad-request-{i}';assert run_request(text,sources=[good],destination=out)['status']=='needs_input' and not out.exists()


def test_overlong_bar_and_manual_scale_conflicts_preserve_originals(tmp_path):
    p=raster(tmp_path);assert run_request(Q,sources=[p],destination=tmp_path/'b')['status']=='succeeded'
    src=tmp_path/'b/microscopy.pptx';wrong=tmp_path/'corrupt.pptx'
    patch_pptx(src,wrong,[{'slide':1,'semantic_id':'micro:overview:label','text':'wrong'}])
    for i,(old,q) in enumerate([(wrong,'把显微图总览的比例尺改为 25 nm'),(src,'把显微图局部放大图的比例尺改为 12 mm')]):
        original=old.read_bytes();o=tmp_path/f'no-{i}.pptx'
        assert run_request(q,sources=[old],destination=o)['status']=='failed' and not o.exists() and old.read_bytes()==original


def test_unit_conversion_and_no_request_to_segment_are_honored(tmp_path):
    p=raster(tmp_path);out=tmp_path/'new'
    st=run_request('保留显微原图，制作 0.05 µm 比例尺和 ROI [40,20,80,57] 局部放大图，不要统计颗粒',
                   sources=[p],destination=out,assemble=True)
    assert st['status']=='succeeded'
    rows=read_inventory(out/'microscopy.pptx')['slides'][0]['shapes']
    assert next(r['text'] for r in rows if r.get('semantic_id')=='micro:overview:label')=='0.05 µm'
    revised=tmp_path/'r.pptx'
    assert run_request('把放大图的比例尺改为 0.01 µm',sources=[out/'microscopy.pptx'],destination=revised)['status']=='succeeded'
    panels=checks(revised)['panels']
    assert [x['label'] for x in panels]==['0.05 µm','0.01 µm']
    assert abs(panels[1]['observed_length']-.01)<1e-6

def test_scale_length_cannot_be_lost_behind_editable_modifier(tmp_path):
    p=raster(tmp_path)
    info=raw_plan('保留显微原图为图片，加 50 nm 可编辑比例尺和 ROI [30,20,90,60] 区域框',p)
    assert info['bar_nm']==50 and info['bar_unit']=='nm'
    ambiguous=raw_plan('保留显微原图，预定 50 nm 此处还有一项，画比例尺',p)
    assert ambiguous['missing']


def test_tiff_scale_request_does_not_require_user_to_know_a_modality_keyword(tmp_path):
    src=raster(tmp_path)
    state=run_request('保留原图为图片，请加 0.05 µm 可编辑的比例尺',sources=[src],destination=tmp_path/'auto')
    assert state['status']=='succeeded',state
    assert checks(tmp_path/'auto/microscopy.pptx')['panels'][0]['label']=='0.05 µm'


def test_rendered_scale_revision_changes_only_the_external_footer(tmp_path):
    import shutil,subprocess
    lo=shutil.which('soffice') or shutil.which('libreoffice')
    if not lo:pytest.skip('LibreOffice unavailable')
    fitz=pytest.importorskip('fitz');np=pytest.importorskip('numpy')
    p=raster(tmp_path);folder=tmp_path/'b';assert run_request(Q,sources=[p],destination=folder)['status']=='succeeded'
    src=folder/'microscopy.pptx';dst=tmp_path/'revised.pptx'
    assert run_request('把显微图总览的比例尺改为 25 nm',sources=[src],destination=dst)['status']=='succeeded'
    subprocess.run([lo,'-env:UserInstallation='+(tmp_path/'profile').as_uri(),'--headless','--convert-to','pdf',
        '--outdir',str(tmp_path),str(src),str(dst)],capture_output=True,check=True,timeout=90)
    def px(name):
        with fitz.open(tmp_path/(name+'.pdf')) as pdf:
            assert len(pdf)==1
            pg=pdf[0];pm=pg.get_pixmap(matrix=fitz.Matrix(1.2,1.2),alpha=False)
            return np.frombuffer(pm.samples,np.uint8).reshape(pm.height,pm.width,3).astype(int)
    before,after=px('microscopy'),px('revised');y,x=np.where(abs(before-after).max(axis=2)>2)
    assert len(x)>20 and x.max()<before.shape[1]/2 and y.min()>.86*before.shape[0]


def test_saved_scale_before_value_is_a_binding_not_a_new_measurement(tmp_path):
    src=raster(tmp_path);folder=tmp_path/'native'
    assert run_request(Q,sources=[src],destination=folder)['status']=='succeeded'
    deck=folder/'microscopy.pptx';digest=sha256(deck.read_bytes()).hexdigest()
    q='已保存的显微图 PPT 只改总览的比例尺：将 0.05 µm 改成 30 nm。局部图的比例尺不要动，另存一份。'
    out=tmp_path/'updated.pptx'
    assert run_request(q,sources=[deck],destination=out)['status']=='succeeded'
    labels={r['id']:r['label'] for r in checks(out)['panels']}
    assert labels['micro:overview:calibration']=='30 nm' and labels['micro:detail:calibration']==next(r['label'] for r in checks(deck)['panels'] if r['id']=='micro:detail:calibration')
    for bad in [q.replace('0.05 µm','0.5 µm'),q.replace('局部图的比例尺不要动','总览的比例尺不要动'),
                q+' 同时换掉原图']:
        out=tmp_path/'forbidden.pptx';assert run_request(bad,sources=[deck],destination=out)['status']!='succeeded'
        assert not out.exists() and sha256(deck.read_bytes()).hexdigest()==digest
    for qbad,kw in [('把显微图总览的比例尺改为 0 nm',{}),(q,{'assemble':True}),(q,{'allow_host':True})]:
        blocked=run_request(qbad,sources=[deck],destination=tmp_path/'no.pptx',**kw)
        assert blocked['status']=='needs_input' and not (tmp_path/'no.pptx').exists()
