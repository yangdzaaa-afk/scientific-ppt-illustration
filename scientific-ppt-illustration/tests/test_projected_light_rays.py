# SPDX-License-Identifier: MIT
"""Real user-entry outputs: page light rays must not be stretched by the projected aspect."""
import json,math,sys
from pathlib import Path
from pptx import Presentation
import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from scientific_ppt import run_request
from pptx_primitives import U


def deck(tmp,nodes):
    src=tmp/'scene.json';src.write_text(json.dumps({'schema_version':1,'page':{'width':620,'height':420},'objects':nodes}))
    dst=tmp/'slide.pptx'
    state=run_request('按这份场景方案原样生成可编辑的 PPT',sources=[src],destination=dst)
    assert state['status']=='succeeded',state
    return Presentation(dst).slides[0].shapes


def check_site(node,center,r,aspect,light,rim,shadow):
    b,g,edge=node.shapes
    def page(who,u,v):return ((who.left+u*who.width)/U,(who.top+v*who.height)/U)
    def point(d,f):
        reach=f/math.hypot(d[0]/r,d[1]/(r*aspect))
        return tuple(a+t*reach for a,t in zip(center,d))
    assert page(b,.5,.5)==pytest.approx(center,abs=.00011)
    assert (b.width/U,b.height/U)==pytest.approx((2*r,2*r*aspect),abs=.00011)
    fx=b._element.xpath('./p:spPr/a:gradFill/a:path/a:fillToRect')[0]
    pos=page(b,int(fx.get('l'))/100000,int(fx.get('t'))/100000)
    # Each normalized focus station is rounded to 1/100000 of its own native box.
    assert pos==pytest.approx(point(light,.6),abs=.002)
    assert page(g,.5,.5)==pytest.approx(point(light,.6),abs=.00011)
    if shadow:
        direction=float(b._element.xpath('./p:spPr/a:effectLst/a:outerShdw/@dir')[0])/60000
        assert direction==pytest.approx(math.degrees(math.atan2(-light[1],-light[0]))%360,abs=.00002)
    path=edge._element.xpath('./p:spPr/a:custGeom/a:pathLst/a:path')[0]
    def native(pt):return page(edge,int(pt.get('x'))/int(path.get('w')),int(pt.get('y'))/int(path.get('h')))
    a,z=native(path[0][0]),native(path[1][-1])
    # Remove the opposite tangent offsets of the two arc endpoints.
    axis=tuple((.5*p+.54*q)/1.04 for p,q in zip(a,z))
    assert axis==pytest.approx(point(rim,(.5*.63+.54*.67)/1.04),abs=.0015)
    assert all(math.hypot((x-center[0])/r,(y-center[1])/(r*aspect))<1.0001
               for row in path for x,y in (native(p) for p in row))


def test_curved_reflections_follow_authored_page_rays_not_scaled_coordinate_axes(tmp_path):
    params=[(.23,[-1,-1],[.8,-.6]),(3.3,[.75,-1],[-1,-.54]),(1,[2,3],[-4,-5]),
            (.1,[.017,-1],[1,.01]),(4,[-1,-.14],[.021,1]),(.32,[1,0],[0,-1])]
    nodes=[]
    for i,(aspect,light,rim) in enumerate(params):
        nodes.append({'id':'S'+str(i),'type':'sphere_material','geometry':{
            'frame':{'center':[50+i*98,202.125],'radius':29.875},
            'material':{'material':'metal','base_rgb':'4D788A'},
            'appearance':{'kind':'projected_gloss','aspect_y':aspect,'light_from':light,'rim_light_from':rim,'shadow':True}}})
    shapes=deck(tmp_path,nodes)
    for i,(aspect,light,rim) in enumerate(params):
        check_site(shapes[i],(50+i*98,202.125),29.875,aspect,light,rim,True)


def test_surface_rows_share_page_light_even_when_each_row_has_different_radii(tmp_path):
    light=[3,-4];rim=[-4,-2]
    rows=[{'start':[80,90],'end':[350,90],'sites':['a','b'],'radii':[40,11]},
          {'start':[100,210],'end':[380,210],'sites':['b','a'],'radii':[19,43]}]
    sh=deck(tmp_path,[{'id':'rows','type':'projected_surface','geometry':{'rows':rows,'radii':[30,10],
        'palette':{'a':'505D73','b':'8E7A6C'},'appearance':{'gloss':True,'light_from':light,'rim_light_from':rim}}}])[0]
    for row,spec in zip(sh.shapes,rows,strict=True):
        rx,ry=spec['radii']
        for obj,center in zip(row.shapes,(spec['start'],spec['end']),strict=True):
            check_site(obj,center,rx,ry/rx,light,rim,False)
