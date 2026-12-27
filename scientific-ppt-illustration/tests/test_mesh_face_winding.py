# SPDX-License-Identifier: MIT
"""A cyclic start is not model data; a reversal is. Test both native emitters."""
from pathlib import Path
import math,sys
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from spatial_geometry import Mesh,MeshLayer,Camera,prepare_mesh_scene,draw_mesh,_clip_near
from mesh_face_winding import oriented
from pptx_primitives import Canvas

L=[(3,1),(1,1),(1,3),(0,3),(0,0),(3,0)]
U=[(2,4),(2,1),(1,1),(1,4),(0,4),(0,0),(3,0),(3,4)]
def as_3d(uv,z=0):
    # Literal model-space plane with nonzero normal in each axis.
    return [(x,y,z+.25*x-.30*y) for x,y in uv]
def layers(poly,shift,rev=False):
    poly=poly[::-1] if rev else poly
    face=tuple((i+shift)%len(poly) for i in range(len(poly)))
    plate=Mesh(as_3d(poly,.4),[face]);base=Mesh(as_3d([(-2,-2),(6,-2),(6,6),(-2,6)],-2),[(0,1,2,3)])
    return [MeshLayer('carrier',base,'99AA88'),MeshLayer('coating',plate,'D07E91')]
def camera(proj):return Camera(projection=proj,origin=(110,100),scale=16,focal_distance=35,near=1)
def shape_bounds(commands):
    p=[r[1:] for r in commands if r[0]!='Z']
    return set((round(x,7),round(y,7)) for x,y in p)

@pytest.mark.parametrize('poly',[L,U],ids=['stepped','double-arm'])
@pytest.mark.parametrize('proj',['orthographic','perspective'])
@pytest.mark.parametrize('cull',[True,False])
def test_all_cyclic_starts_agree_in_geometry_light_and_culling(poly,proj,cull):
    cam=camera(proj);opts={'cull_backfaces':cull,'light':(-.25,.30,1),'ambient':.25,'seam_width':0}
    controls={}
    for rev in (False,True):
        for i in range(len(poly)):
            prepared=prepare_mesh_scene(layers(poly,i,rev),cam,**opts)
            faces=[f for f in prepared.faces if f[1]=='coating']
            if cull and rev:assert not faces;continue
            face,=faces
            # Light is exactly parallel to the authored forward face normal.
            assert face[-1]==('342024' if rev else 'D07E91')
            pts=shape_bounds(face[3]);assert len(pts)==len(poly)
            if rev not in controls:controls[rev]=pts
            assert pts==controls[rev]

@pytest.mark.parametrize('proj',['perspective','orthographic'])
def test_direct_draw_mesh_agrees_with_real_scene_emitters(proj):
    cam=camera(proj)
    # Both outputs are real custom-geometry native paths, not a helper-only test.
    for i in range(6):
        plate=layers(L,i)[-1];c=Canvas(300,210)
        g=draw_mesh(c,'Face',plate.mesh,cam,fill=plate.fill,light=(-.25,.3,1),seam_width=0)
        assert len(g.shapes)==1
        elem=g.shapes[0]._element
        assert elem.xpath('./p:spPr/a:solidFill/a:srgbClr')[0].get('val')=='D07E91'
        assert len(elem.xpath('./p:spPr/a:custGeom/a:pathLst/a:path/a:lnTo'))==len(L)-1

@pytest.mark.parametrize('ring',[
    [(0,0),(3,3),(0,3),(3,0)],                       # bowtie
    [(0,0),(3,0),(3,3),(2,0),(0,3)],                 # touches an unrelated side
    [(0,0),(3,0),(3,2),(3,1),(1,3),(0,2)],           # retracts along preceding edge
    [(0,0),(3,0),(2,2),(0,0),(0,3)],                # repeated corner
    [(math.cos(4*math.pi*i/5), math.sin(4*math.pi*i/5)) for i in range(5)]])
def test_uncertain_or_self_intersecting_rings_do_not_gain_orientation(ring):
    with pytest.raises(ValueError,match='boundary|coincident|Backtracking'):
        prepare_mesh_scene(layers(ring,0),camera('orthographic'),cull_backfaces=False)

def test_concave_near_plane_disjoint_spans_not_joined():
    c=Camera(projection='perspective',focal_distance=5,near=1)
    # On a sloped U shape, cut across the two prongs: a single close path
    # cannot certify two separate visible polygons.
    q=[(x,y,6-y) for x,y in U]
    with pytest.raises(ValueError,match='Multiple near-plane'): _clip_near(q,c)
    # One interval crossing in a convex quadrilateral retains its original valid cut.
    assert len(_clip_near([(0,0,3),(1,0,3),(1,2,5),(0,2,5)],c))==4

def test_valid_convex_and_existing_first_three_requirement():
    normal=(0.,0.,1.)
    for uv in [[(0,0),(2,0),(2,2),(0,2)],[(0,0),(1,0),(2,1),(2,2),(0,2)]]:
        assert oriented([(x,y,0) for x,y in uv],normal) is normal
    with pytest.raises(ValueError):Mesh([(0,0,0),(1,0,0),(2,0,0),(0,1,0)],[(0,1,2,3)])
    with pytest.raises(ValueError,match='planar'):Mesh([(0,0,0),(2,0,0),(2,2,0),(0,1,1)],[(0,1,2,3)])

def test_winding_recovery_on_other_coordinate_planes_and_translations():
    for coords,n in ((lambda x,y:(0,x,y),(1.,0.,0.)),(lambda x,y:(y,0,x),(0.,1.,0.)),(lambda x,y:(x,y,0),(0.,0.,1.))):
        q=[tuple(7e8+c for c in coords(x,y)) for x,y in L]
        assert oriented(q,tuple(-a for a in n))==pytest.approx(n)

def test_hard_face_budget_is_local_to_nonconvex_validation():
    uv=[(math.cos(2*math.pi*i/260),math.sin(2*math.pi*i/260),0) for i in range(260)]
    normal=(0.,0.,1.);assert oriented(uv,normal) is normal
    uv[1]=(0,0,0)
    with pytest.raises(ValueError,match='budget'):oriented(uv,normal)


def test_comparison_budget_counts_only_complex_boundaries():
    b=[9];ring=[(x,y,0) for x,y in L]
    assert oriented(ring,(0,0,-1),b)==pytest.approx((0,0,1)) and b==[0]
    assert oriented([(0,0,0),(1,0,0),(1,1,0),(0,1,0)],(0,0,1),b)==(0,0,1) and b==[0]
    with pytest.raises(ValueError,match='comparison budget'):oriented(ring,(0,0,-1),b)


def test_actual_fixture_pipeline_does_not_reorder_winding_or_flatten_the_notch(tmp_path):
    from scientific_ppt import run_request
    from edit_native import N
    from lxml import etree as E
    import json
    from zipfile import ZipFile
    src=tmp_path/'author.json';model={'schema_version':1,'page':{'width':220,'height':110},
        'objects':[{'id':'Sample','type':'mesh_scene','geometry':{'camera':{'azimuth':0,'elevation':0,'origin':[60,85],'scale':20},
        'layers':[{'name':'Notched','vertices':as_3d(L),'faces':[list(range(6))],'fill':'986841'}],
        'ambient':1,'seam_width':0}}]};src.write_text(json.dumps(model))
    dst=tmp_path/'native.pptx';r=run_request('按这份场景方案原样导出可编辑PPT，保留几何和遮挡关系',sources=[src],destination=dst)
    assert r['status']=='succeeded'
    def read(p):
        with ZipFile(p) as z:return E.fromstring(z.read('ppt/slides/slide1.xml'))
    a=read(dst);name='Sample / Notched / face 0';face=a.find('.//p:sp',N)
    assert face.find('p:nvSpPr/p:cNvPr',N).get('name')==name and len(face.findall('.//a:lnTo',N))==5
    assert not a.xpath('//p:pic|//a:blip',namespaces=N)
    ed=tmp_path/'one-edit.pptx';assert run_request(f'只把第1页形状“{name}”的填充颜色改为 #998453',sources=[dst],destination=ed)['status']=='succeeded'
    face.find('p:spPr/a:solidFill/a:srgbClr',N).set('val','998453')
    assert E.tostring(a,method='c14n')==E.tostring(read(ed),method='c14n')
