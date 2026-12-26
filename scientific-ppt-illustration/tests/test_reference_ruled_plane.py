# SPDX-License-Identifier: MIT
import json
from hashlib import sha256
from pathlib import Path
import sys
from zipfile import ZipFile

import pytest
from PIL import Image,ImageDraw
from lxml import etree

np=pytest.importorskip('numpy');pytest.importorskip('scipy');pytest.importorskip('skimage');pytest.importorskip('shapely')
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from reference_ruled_plane import propose
from scientific_ppt import run_request
from edit_native import patch_pptx,N


def fixture(tmp, variant):
    # Integer high-resolution screen geometry, generated independently of the reader.
    im=Image.new('RGB',(320,225),'white');draw=ImageDraw.Draw(im)
    q=[[28,48],[230,28],[246,168],[44,188]];ground='E6D7B8';ink='345977';other='A3442C'
    if variant=='perspective':q[2][0]-=9
    if variant=='same':other=ink
    def poly(x,y,r,b,c):
        def pt(u,v):return tuple(q[0][k]+u*(q[1][k]-q[0][k])+v*(q[3][k]-q[0][k]) for k in range(2))
        draw.polygon([pt(x,y),pt(r,y),pt(r,b),pt(x,b)],fill='#'+c)
    U=[(.07,.11),(.23,.27),(.60,.64),(.79,.84)];V=[(.11,.154),(.37,.421),(.75,.8)]
    poly(0,0,1,1,ground)
    def axis_u():
        for l,r in U:poly(l,0,r,1,ink)
    def axis_v():
        for t,b in V:poly(0,t,1,b,other)
    if variant=='upper-u':axis_v();axis_u()
    elif variant not in ('flat','one'):axis_u();axis_v()
    elif variant=='one':poly(.32,0,.36,1,ink)
    if variant=='occluded':poly(.22,.25,.58,.67,'9047BE')
    if variant=='broken':poly(.605,.52,.635,.68,ground)
    if variant=='mixed':poly(*[U[1][0],V[1][0],U[1][1],V[1][1]],ink)
    if variant=='other-object':draw.rectangle((276,77,292,95),fill='#376372')
    src=tmp/'source.png';im.save(src)
    d=dict(source_sha256=sha256(src.read_bytes()).hexdigest(),id='Ruled',corners_px=q,ground=ground,u_ink=ink)
    if variant not in ('flat','one'):d['v_ink']=other
    if variant=='stale':d['source_sha256']='f'*64
    f=tmp/'reviewed.json';f.write_text(json.dumps(d));return src,f


@pytest.mark.parametrize('variant',['upper-u','upper-v'])
def test_unified_build_native_leaves_clipped_at_crossings_and_edit(tmp_path,variant):
    src,d=fixture(tmp_path,variant);out=tmp_path/'measured'
    s=propose(src,d,out,whole_page=True);assert s['status']=='review_required' and s['band_counts']==[4,3] and not s['pptx_written']
    info=json.loads((out/'measurement.json').read_text());assert info['crossing_visible_ink']==variant[-1]
    lower='v' if variant[-1]=='u' else 'u';group=json.loads((out/'group.json').read_text())
    leaf=next(c for g in group['children'][1:] for c in g['children'] if c['id']=='Ruled-'+lower+'-01')
    assert sum(v[0]=='M' for v in leaf['geometry']['commands'])==1+(4 if lower=='v' else 3)
    req='按这张参考图原样重建可编辑的 PPT，保留格栅，不添加隐藏结构。'
    blocked=run_request(req,sources=[src],destination=tmp_path/'blocked')
    assert blocked['status']=='needs_input' and 'review_visible_ruled_plane' in blocked['reference_inspection'] and not(tmp_path/'blocked').exists()
    result=run_request(req,sources=[src,out/'candidate-plan.json'],destination=tmp_path/'native')
    p=tmp_path/'native'/'figure.pptx';assert result['status']=='succeeded' and p.is_file()
    edited=tmp_path/'edited.pptx';patch_pptx(p,edited,[dict(slide=1,name=leaf['id'],fill_rgb='1234CD')])
    with ZipFile(p) as z,ZipFile(edited) as zz:
        assert not any(n.startswith('ppt/media/') for n in z.namelist())
        sxml=etree.fromstring(z.read('ppt/slides/slide1.xml'))
        assert len(sxml.xpath('.//p:sp',namespaces=N))==8 and not sxml.xpath('.//p:pic',namespaces=N)
        assert set(n for n in z.namelist() if z.read(n)!=zz.read(n))=={'ppt/slides/slide1.xml'}
    assert sha256(src.read_bytes()).hexdigest()==info['source_sha256']


@pytest.mark.parametrize('variant',['flat','one','same','occluded','mixed','broken','perspective'])
def test_never_extrapolate_missing_rows_or_guess_a_crossing(tmp_path,variant):
    src,d=fixture(tmp_path,variant);out=tmp_path/'review';r=propose(src,d,out,whole_page=True)
    assert r['status']=='no_candidate' and r['reason']
    assert [p.name for p in out.iterdir()]==['measurement.json']


@pytest.mark.parametrize('variant,whole',[('other-object',True),('upper-v',False)])
def test_mixed_or_not_declared_whole_page_yields_only_local_group(tmp_path,variant,whole):
    src,d=fixture(tmp_path,variant);out=tmp_path/'m';r=propose(src,d,out,whole_page=whole)
    assert r['status']=='review_required' and (out/'group.json').exists() and not (out/'candidate-plan.json').exists()


def test_stale_source_or_existing_destination_is_never_written(tmp_path):
    src,d=fixture(tmp_path,'stale');p=tmp_path/'new'
    with pytest.raises(ValueError,match='SHA'):propose(src,d,p)
    assert not p.exists()
    p.mkdir();(p/'keep').write_text('keep')
    with pytest.raises(FileExistsError):propose(src,d,p)
    assert (p/'keep').read_text()=='keep'


@pytest.mark.parametrize('variant,ok',[('upper-u',True),('upper-v',True),('flat',False),('other-object',False),('broken',False)])
def test_isolated_page_reuses_outer_contour_only_after_declared_review(tmp_path,variant,ok):
    src,f=fixture(tmp_path,variant);d=json.loads(f.read_text());q=d['corners_px'];d['corners_px']='single-visible-paper-island';f.write_text(json.dumps(d))
    out=tmp_path/'out';r=propose(src,f,out,whole_page=True)
    assert r['reviewed_page_candidate']==ok
    if ok:
        m=json.loads((out/'measurement.json').read_text())
        assert len(m['measured_corners_px'])==4 and m['outline_mask_self_iou']>.97 and m['pre_affine_closure_error_px']<=.8
        assert np.max(np.linalg.norm(np.array(q)-m['measured_corners_px'],axis=1))<1.5
        assert m['crossing_visible_ink']==variant[-1] and r['band_counts']==[4,3]
    else:assert not(out/'group.json').exists()


@pytest.mark.parametrize('fault',['void','page-edge','low-contrast','real-perspective','bad-axes'])
def test_single_island_refuses_missing_paint_or_unsupported_outline(tmp_path,fault):
    src,f=fixture(tmp_path,'upper-v');d=json.loads(f.read_text());d['corners_px']='single-visible-paper-island'
    im=Image.open(src).convert('RGB');draw=ImageDraw.Draw(im)
    if fault=='void':draw.rectangle((100,85,116,96),fill='white')
    if fault=='page-edge':draw.point((0,25),fill='#123456')
    if fault=='low-contrast':d['ground']='FAFAFA'
    if fault=='real-perspective':
        # Replace outside outline, retain declared colors; do not coerce a trapezoid.
        im=Image.new('RGB',im.size,'white');draw=ImageDraw.Draw(im)
        draw.polygon([(25,50),(230,25),(210,170),(60,184)],fill='#'+d['ground'])
    if fault=='bad-axes':d['u_ink'],d['v_ink']=d['v_ink'],d['u_ink']
    im.save(src);d['source_sha256']=sha256(src.read_bytes()).hexdigest();f.write_text(json.dumps(d))
    out=tmp_path/'bad';r=propose(src,f,out,whole_page=True)
    assert r['status']=='no_candidate' and not(out/'group.json').exists()
