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


def weave_fixture(tmp, variant='intact'):
    # Flat rectangular looms; no inference of a repeating weave is valid.
    src=tmp/'weave.png';im=Image.new('RGB',(244,188),'white');draw=ImageDraw.Draw(im)
    u=[(24,32),(71,83),(146,156),(199,213)]
    v=[(35,47),(81,89),(137,150)]
    pattern=['uvu','vuu','uvv','vuv'];ground,u_color,v_color='E8D9BC','275586','A44E32'
    def rect(l,t,r,b,color):draw.rectangle((l,t,r-1,b-1),fill='#'+color)
    rect(12,12,232,176,ground)
    for l,r in u:rect(l,12,r,176,u_color)
    for t,b in v:rect(12,t,232,b,v_color)
    for row,(l,r) in zip(pattern,u):
        for owner,(t,b) in zip(row,v):
            if owner=='u':rect(l,t,r,b,u_color)
    if variant=='split':rect(74,83,77,86,u_color if pattern[1][1]=='v' else v_color)
    if variant=='missing':rect(72,82,82,88,ground)
    im.save(src)
    decl=dict(source_sha256=sha256(src.read_bytes()).hexdigest(),id='Interlace',
              corners_px=[[12,12],[232,12],[232,176],[12,176]],ground=ground,u_ink=u_color,
              v_ink=v_color,crossings='measure-visible')
    return src,decl,pattern


def test_read_each_visible_junction_without_assuming_global_depth_or_parity(tmp_path):
    src,decl,pattern=weave_fixture(tmp_path);d=tmp_path/'review.json';d.write_text(json.dumps(decl))
    out=tmp_path/'measured';s=propose(src,d,out,whole_page=True)
    assert s['status']=='review_required' and s['band_counts']==[4,3]
    info=json.loads((out/'measurement.json').read_text())
    assert info['crossing_visible_ink']=='per_junction'
    assert info['visible_ink_by_u_then_v']==[list(row) for row in pattern]
    _,ug,vg=json.loads((out/'group.json').read_text())['children']
    for group,rows,other in [(ug,pattern,'v'),(vg,list(zip(*pattern)),'u')]:
        for leaf,row in zip(group['children'],rows):
            assert sum(cmd[0]=='M' for cmd in leaf['geometry']['commands'])==1+row.count(other)
    del decl['crossings'];d.write_text(json.dumps(decl))
    assert propose(src,d,tmp_path/'without-opt-in')['reason']=='unresolved_or_inconsistent_crossings'


@pytest.mark.parametrize('variant',['split','missing'])
def test_even_opt_in_refuses_an_ambiguous_or_unmarked_junction(tmp_path,variant):
    src,decl,_=weave_fixture(tmp_path,variant);d=tmp_path/'review.json';d.write_text(json.dumps(decl))
    out=tmp_path/'reject';s=propose(src,d,out,whole_page=True)
    assert s['status']=='no_candidate' and s['reason']=='unresolved_or_inconsistent_crossings'
    assert [p.name for p in out.iterdir()]==['measurement.json']


@pytest.mark.parametrize('bad',['checkerboard',{'owners':['u','v']}])
def test_declaration_cannot_supply_a_crossing_pattern(tmp_path,bad):
    src,decl,_=weave_fixture(tmp_path);decl['crossings']=bad;d=tmp_path/'review.json';d.write_text(json.dumps(decl))
    with pytest.raises(ValueError,match='measure-visible'):propose(src,d,tmp_path/'out')
    assert not (tmp_path/'out').exists()


@pytest.mark.parametrize('caption',['两组细条带，保留交叉处实际可见的颜色','平行深色标线，不添加阴影','interwoven mesh'])
def test_matte_strips_disclosed_in_reference_handoff(tmp_path,caption):
    src,_,_=weave_fixture(tmp_path)
    r=run_request('按这张参考图原样重建可编辑的 PPT，'+caption,sources=[src],destination=tmp_path/'blocked')
    assert r['status']=='needs_input'
    assert 'measure-visible' in r['reference_inspection']['review_visible_ruled_plane']['scope']
    assert not (tmp_path/'blocked').exists()
