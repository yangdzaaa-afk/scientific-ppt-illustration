# SPDX-License-Identifier: MIT
"""Rectangle-frame shading stations must stay with the actual material under roll."""
import json,math,sys
from pathlib import Path
from pptx import Presentation
import pytest
np=pytest.importorskip("numpy",reason="independent source-frame oracle uses NumPy, not the material compiler")
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from material_compiler import GeometryFrame,MaterialSpec,MaterialBudget,prepare_material,emit_material
from pptx_primitives import Canvas
from scientific_ppt import run_request

def rotation(deg):
    a=math.radians(deg);return np.array([[math.cos(a),-math.sin(a)],[math.sin(a),math.cos(a)]])

def rgba(shape,pts):
    grad,=shape._element.xpath('./p:spPr/a:gradFill');lin=grad.find('{*}lin')
    assert lin.get('scaled')=='0'
    v=rotation(int(lin.get('ang'))/60000)[:,0]
    x,y,w,h=np.array([shape.left,shape.top,shape.width,shape.height])/10160.
    corners=np.array([[x,y],[x+w,y],[x,y+h],[x+w,y+h]])@v
    loc=(pts@v-corners.min())/(corners.max()-corners.min())
    stops=grad.find('{*}gsLst');pos=[];data=[]
    for gs in stops:
        c=gs.find('{*}srgbClr');color=c.get('val');value=c.find('{*}alpha')
        pos.append(int(gs.get('pos'))/100000);data.append([int(color[k:k+2],16) for k in (0,2,4)]+[int(value.get('val'))/1000 if value is not None else 100.])
    assert pos[0]==0 and pos[-1]==1 and pos==sorted(pos)
    return np.stack([np.interp(loc,pos,col) for col in np.array(data).T],axis=1)

def render(plan,path):
    c=Canvas(640,480);g=emit_material(c,'source',plan);c.save(path)
    return Presentation(path).slides[0].shapes[0]

@pytest.mark.parametrize('mat,w,h,angle,opacity',[('metal',63,215,47,100),('ceramic',163.3,88.7,-38.54,47),('matte-polymer',45.3,272.2,122.8,68)])
def test_saved_cylinder_stations_have_declared_source_normals(tmp_path,mat,w,h,angle,opacity):
    center=np.array([301.27,221.06]);R=rotation(angle);local=np.array([-.61,.37,.74]);local/=np.linalg.norm(local)
    l=[*(R@local[:2]),local[2]]
    spec=MaterialSpec(mat,'567286',light_direction=tuple(map(float,l)),opacity=opacity,highlight_width=.29,roughness=.28,
                      edge_darkening=.64,specular_strength=.72,texture_strength=0,contact_strength=0)
    plan=prepare_material(GeometryFrame('cylinder_side',center.tolist(),(w,h),angle),spec)
    deck=render(plan,tmp_path/'material.pptx');layers={s.name.split(' / ')[1].split('-')[0]:s for s in deck.shapes}
    assert set(layers)=={'base','diffuse','specular','rim'} and len(deck._element.xpath('.//a:gs'))==plan.cost.gradient_stops
    # Directly sample the physically declared transverse normals, not the
    # path's enclosing box, at three different heights along the cylinder.
    def points(u):
        return np.concatenate([np.stack([u*w/2,np.full(len(u),y*h)],axis=1)@R.T+center for y in (-.35,0,.35)])
    u=np.linspace(-1,1,17);base=np.array([0x56,0x72,0x86]);dark=np.rint(.36*base+.64*np.array([0x10,0x19,0x25]))
    lit=np.rint((1-(.28 if mat=='metal' else .22))*base+(.28 if mat=='metal' else .22)*255)
    L=np.maximum(0,u*local[0]+np.sqrt(1-u*u)*local[2]);f=.18+.82*L
    desired=np.rint((1-f[:,None])*dark+f[:,None]*lit)
    got=rgba(layers['diffuse'],points(u));assert np.max(abs(got[:,:3]-np.tile(desired,(3,1))))<.035
    u=np.linspace(-1,1,33);half=local.copy();half[2]+=1;half/=np.linalg.norm(half);width=.29*(.65+.7*.28)
    aa=opacity*.72*(1-.45*.28)*np.maximum(0,u*half[0]+np.sqrt(1-u*u)*half[2])**(2/max(.02,width)**2)
    got=rgba(layers['specular'],points(u));assert np.max(abs(got[:,3]-np.tile(aa,3)))<.025

@pytest.mark.parametrize('a',[23.7,-51.8])
def test_plane_same_local_paint_after_co_rotation(tmp_path,a):
    center=np.array([271.81,175.172]);wh=[180,43];light=np.array([.63,-.74,1]);R=rotation(a)
    uv=np.array([[(i/16-.5)*wh[0],(j/10-.5)*wh[1]] for i in range(1,16) for j in range(1,10)])
    result=[]
    for roll,rot in [(0,np.eye(2)),(a,R)]:
        s=MaterialSpec('metal','547283',light_direction=tuple(map(float,(*rot@light[:2],light[2]))),opacity=68,contact_strength=0)
        plan=prepare_material(GeometryFrame('plane',center.tolist(),wh,roll),s);g=render(plan,tmp_path/f'{roll}.pptx')
        result.append({sh.name:rgba(sh,uv@rot.T+center) for sh in g.shapes if sh._element.xpath('./p:spPr/a:gradFill/a:lin')})
    assert result[0].keys()==result[1].keys() and len(result[0])==2
    for k in result[0]:assert np.max(abs(result[0][k]-result[1][k]))<.015

def test_unrepresentable_stations_or_over_budget_are_not_dropped(tmp_path):
    mat=MaterialSpec('metal','547283',specular_strength=.87,contact_strength=0)
    p=prepare_material(GeometryFrame('cylinder_side',(320,200),(56,200),37),mat)
    old=prepare_material(GeometryFrame('cylinder_side',(320,200),(56,200)),mat)
    assert p.cost.gradient_stops>old.cost.gradient_stops and p.cost.shapes==old.cost.shapes
    with pytest.raises(ValueError,match='gradient_stops'):
        prepare_material(p.frame,mat,budget=MaterialBudget(max_gradient_stops=old.cost.gradient_stops))
    src=tmp_path/'narrow.json';src.write_text(json.dumps({'schema_version':1,'page':{'width':2400,'height':2400},'objects':[{'id':'thin','type':'material','geometry':{'frame':{'kind':'cylinder_side','size':[.1,2500],'center':[1200,1200],'rotation_deg':45},'material':{'material':'metal','base_rgb':'547283','light_direction':[-.8,0,1],'contact_strength':0}}}]}))
    d=tmp_path/'thin.pptx';r=run_request('按这份场景方案原样生成可编辑的 PPT',sources=[src],destination=d)
    assert r['status']=='failed' and 'native gradient precision' in str(r['nodes']) and not d.exists()

@pytest.mark.parametrize('w,h,roll',[(.1,.1,.01),(.111,.559,.0001),(1.3,5.5,89.999999)])
def test_tiny_legal_near_cardinal_domain_clips_endpoints(w,h,roll):
    mat=MaterialSpec('metal','324256',light_direction=(.62,-.3,.7),contact_strength=0)
    p=prepare_material(GeometryFrame('plane',(102.12317,79.92129),(w,h),roll),mat)
    for layer in p.layers:
        if layer.fill.kind=='linear':
            assert layer.fill.stops[0][0]==0 and layer.fill.stops[-1][0]==100
