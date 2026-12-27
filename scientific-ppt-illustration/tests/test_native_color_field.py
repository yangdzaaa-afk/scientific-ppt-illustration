# SPDX-License-Identifier: MIT
"""Actual DrawingML affine gradient decode, adaptive ramps and finite caps."""
from dataclasses import replace,FrozenInstanceError
from itertools import repeat
from math import sin,cos,radians,hypot
from pathlib import Path
import sys
import unittest
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT/'scripts')]
from native_color_field import (ColorFieldError,ColorFieldBudgetError,ColorRamp,FieldBudget,FillFrame,
    fit_ramp,native_frame,lattice_frame,affine_from_vertices,compile_field,rgb)
from pptx_primitives import Canvas,gradient


def decode(shape,point):
    """Expand OOXML directly. Does not call producer field/sample helpers."""
    ns='{http://schemas.openxmlformats.org/drawingml/2006/main}'
    tr=shape._element.find('.//'+ns+'xfrm');off=tr.find(ns+'off');ext=tr.find(ns+'ext')
    x,y=float(off.get('x'))/10160,float(off.get('y'))/10160
    w,h=float(ext.get('cx'))/10160,float(ext.get('cy'))/10160
    fill=shape._element.find('.//'+ns+'gradFill');lin=fill.find(ns+'lin');assert lin.get('scaled')=='0'
    a=radians(int(lin.get('ang'))/60000);vx,vy=cos(a),sin(a)
    values=[vx*u+vy*v for u,v in ((x,y),(x+w,y),(x,y+h),(x+w,y+h))];lo,hi=min(values),max(values)
    t=max(0,min(1,(vx*point[0]+vy*point[1]-lo)/(hi-lo)))
    stops=[]
    for stop in fill.find(ns+'gsLst'):
        color=stop.find(ns+'srgbClr').get('val');stops.append((int(stop.get('pos'))/100000,tuple(int(color[i:i+2],16) for i in (0,2,4))))
    for (a,ca),(b,cb) in zip(stops,stops[1:]):
        if t<=b:
            s=(t-a)/(b-a);return tuple(x+s*(y-x) for x,y in zip(ca,cb))
    return stops[-1][1]


class NativeColorFieldTests(unittest.TestCase):
    def test_true_native_frame_affine_rotations_reflections_aspect_and_viewports(self):
        ramp=ColorRamp(((-3.,'153451'),(0.,'7B9A53'),(2.,'E1BFA0'),(5.,'FFFFFF')))
        for angle in (0,17.123456,89,145,270,350):
            for w,h in ((200,30),(30,200),(115,83)):
                a,b=.015*cos(radians(angle)),.015*sin(radians(angle));field=(a,b,-a*170-b*120)
                canvas=Canvas();fills=[]
                for index,(x,y,ww,hh) in enumerate(((40,30,w,h),(0,0,420,310))):
                    commands=(('M',x,y),('L',x+ww,y),('L',x+ww,y+hh),('L',x,y+hh),('Z',))
                    frame=native_frame(commands);fill=compile_field(field,ramp,frame);fills.append(fill)
                    shape=canvas.path(str(index),commands,gradient(fill.drawing_stops(),fill.angle))
                    for i in range(11):
                        p=(x+ww*i/10,y+hh*(10-i)/10);expected=ramp.color(a*p[0]+b*p[1]+field[2]);actual=decode(shape,p)
                        self.assertLess(max(abs(x-y) for x,y in zip(expected,actual)),.55)
                        self.assertLess(max(abs(x-y) for x,y in zip(fill.color(p),actual)),1e-9)
                for i in range(11):
                    p=(40+w*i/10,30+h*i/10)
                    self.assertLess(max(abs(x-y) for x,y in zip(fills[0].color(p),fills[1].color(p))),1.01)

    def test_rotated_geometry_control_hull_not_ideal_outline(self):
        commands=(('M',40,90),('C',180,-20,270,220,320,90),('L',320,170),('L',40,170),('Z',))
        frame=native_frame(commands)
        self.assertEqual(frame.control_box,(40, -20, 280, 240))
        ramp=ColorRamp(((0.,'000000'),(1.,'FFFFFF')));field=(1/500,1/900,.1)
        fill=compile_field(field,ramp,frame);canvas=Canvas();shape=canvas.path('curved',commands,gradient(fill.drawing_stops(),fill.angle))
        for p in ((40,90),(200,100),(320,170)):
            self.assertLess(max(abs(x-y) for x,y in zip(decode(shape,p),ramp.color(sum(a*b for a,b in zip(field[:2],p))+field[2]))),.55)

    def test_shared_edge_is_same_scalar_at_every_point_not_just_vertex_color(self):
        a,b,c,d=(40,40),(260,100),(240,220),(80,190);values=(.2,.2,1.1,1.1)
        ramp=ColorRamp(((.2,'194956'),(.6,'A1B5C4'),(1.1,'D4A57E')));fills=[]
        for pts,us in (((a,b,c),values[:3]),((a,c,d),(values[0],values[2],values[3]))):
            field=affine_from_vertices(pts,us);path=(('M',*pts[0]),('L',*pts[1]),('L',*pts[2]),('Z',))
            fills.append(compile_field(field,ramp,native_frame(path)))
        for i in range(129):
            t=i/128;p=tuple(x+t*(y-x) for x,y in zip(a,c))
            self.assertLess(max(abs(x-y) for x,y in zip(fills[0].color(p),fills[1].color(p))),.05)
        self.assertGreater(abs(fills[0].angle-fills[1].angle),1)

    def test_adaptive_knots_resolve_narrow_peak_and_exact_color_quantization(self):
        def shader(t):return (20+220*max(0,1-abs(t-.5)*8)**2,45+80*t,90+50*t)
        ramp=fit_ramp(shader,(0,1));self.assertGreater(len(ramp.knots),2)
        worst=max(max(abs(a-b) for a,b in zip(shader(i/1000),ramp.color(i/1000))) for i in range(1001))
        self.assertLess(worst,1.2)
        with self.assertRaises(ColorFieldBudgetError):fit_ramp(shader,(0,1),budget=FieldBudget(max_knots=2))
        with self.assertRaises(ColorFieldBudgetError):fit_ramp(shader,(0,1),budget=FieldBudget(max_samples=2))

    def test_finite_inputs_budget_limits_native_stop_collapse_and_degeneracy(self):
        ramp=ColorRamp(((0.,'000000'),(1.,'FFFFFF')));frame=native_frame((('M',0,0),('L',100,0),('L',100,50),('Z',)))
        for bad in (True,float('nan'),float('inf')):
            with self.assertRaises(ValueError):compile_field((bad,1,0),ramp,frame)
        for rows in (repeat((0,'000000')),((1.,'000000'),(0.,'FFFFFF')),((0.,'000000'),(0.,'FFFFFF'))):
            with self.assertRaises(ValueError):ColorRamp(rows)
        for key in ('max_stops','max_knots','max_samples'):
            for bad in (True,0,1000000):
                with self.assertRaises(ValueError):FieldBudget(**{key:bad})
        with self.assertRaises(ValueError):affine_from_vertices(((0,0),(1,1),(2,2)),(0,1,2))
        with self.assertRaises(ValueError):compile_field((0,0,0),ramp,frame)
        with self.assertRaises(ValueError):replace(frame,viewport=(0,0,50,50))
        with self.assertRaises(ValueError):compile_field((1,0,0),ColorRamp(((1.,'000000'),(1.0000001,'FFFFFF'))),frame)
        with self.assertRaises(ColorFieldBudgetError):compile_field((.01,0,0),ColorRamp(((0.,'000000'),(.5,'123456'),(1.,'FFFFFF'))),frame,budget=FieldBudget(max_stops=2))
        with self.assertRaises(FrozenInstanceError):ramp.knots=()

    def test_local_frames_are_exact_translates_of_one_EMU_grid(self):
        common=(123.456789,87.321765)
        frames=[lattice_frame((('M',*common),('L',*other),('L',*third),('Z',))) for other,third in
                (((265.323456,200.15555),(72.653248,189.34567)),((40.1234,22.54321),(350.98765,111.11111)))]
        result=[]
        for frame in frames:
            x,y,w,h=frame.viewport;gw,gh=frame.grid_extent
            ix,iy=round(common[0]*1016)-round(x*1016),round(common[1]*1016)-round(y*1016)
            result.append((round(x*10160)+ix*10,round(y*10160)+iy*10))
            self.assertEqual((round(w*10160),round(h*10160)),(gw*10,gh*10))
        self.assertEqual(result[0],result[1])


if __name__=='__main__':unittest.main()


def test_observed_alpha_tiles_merge_only_equal_adjacent_cells():
    from native_color_field import quantized_alpha_tiles
    from shapely.geometry import Polygon
    import pytest
    m=[[0,.6,.6,.1],[.3,.6,.6,.1],[.3,.3,0,.9]]
    p=quantized_alpha_tiles(m,[10,20],[2,3],[0,.25,.5,1])
    assert (p['rows'],p['columns'])==(3,4)
    assert p['max_alpha_quantization_error']==pytest.approx(.1)
    parts=[]
    for b in p['paint_bins']:
        for start in range(0,len(b['commands']),5):
            c=b['commands'][start:start+5]
            parts.append((b['opacity'],Polygon([r[1:] for r in c[:4]])))
    for i,(_,a) in enumerate(parts):
        for _,b in parts[:i]:assert a.intersection(b).area==0
    for j,row in enumerate(m):
        for i,value in enumerate(row):
            from shapely.geometry import Point
            found=[op for op,p in parts if p.contains(Point(11+2*i,21.5+3*j))]
            expected=min([0,25,50,100],key=lambda x:(abs(x-value*100),x))
            assert found==([expected] if expected else [])
    assert p['rectangles']==len(parts)


def test_observed_alpha_tiles_fail_closed_on_invalid_input_or_budget():
    from native_color_field import quantized_alpha_tiles,ColorFieldError
    import pytest
    for m in ([[.2],[.2,.3]],[[True]],[[float('nan')]],[[1.1]]):
        with pytest.raises(ColorFieldError):quantized_alpha_tiles(m,[0,0],[1,1],[0,1])
    with pytest.raises(ColorFieldError):quantized_alpha_tiles([[1,0,1]],[0,0],[1,1],[0,1],max_rectangles=1)


def test_observed_alpha_native_bins_render_on_light_and_dark_substrates(tmp_path):
    import shutil,subprocess
    import pytest
    import numpy as np
    from native_color_field import quantized_alpha_tiles
    from scene_compiler import SceneCompiler
    fitz=pytest.importorskip('fitz')
    exe=shutil.which('soffice') or shutil.which('libreoffice')
    if not exe:pytest.skip('optional host-free PDF renderer is unavailable')
    values=[[0,.5,1,.25],[.5,.5,.25,0],[1,0,.25,.75]]
    source='B04020'
    objects=[]
    for i,(left,background) in enumerate(((20,'FFFFFF'),(220,'243040'))):
        objects.append({'id':f'back{i}','type':'rect','geometry':{'x':left,'y':30,'width':180,'height':90},
                        'style':{'fill':background,'stroke':None}})
        plan=quantized_alpha_tiles(values,[left+10,40],[40,20],[0,.25,.5,.75,1])
        objects.append({'id':f'group{i}','type':'group','children':[
            {'id':f'bin{i}-{j}','type':'path','geometry':{'commands':b['commands']},
             'style':{'fill':[source,b['opacity']],'stroke':None}} for j,b in enumerate(plan['paint_bins'])]})
    p=tmp_path/'alpha.pptx'
    SceneCompiler().compile({'schema_version':1,'page':{'width':420,'height':160},'objects':objects}).canvas.save(p)
    subprocess.run([exe,'-env:UserInstallation='+(tmp_path/'profile').as_uri(),'--headless','--convert-to','pdf','--outdir',str(tmp_path),str(p)],check=True,capture_output=True,timeout=90)
    with fitz.open(tmp_path/'alpha.pdf') as doc:
        page=doc[0];pix=page.get_pixmap(matrix=fitz.Matrix(2,2),alpha=False)
        ar=np.frombuffer(pix.samples,np.uint8).reshape(pix.height,pix.width,3)
        fg=np.array(rgb(source),dtype=float)
        for left,bg in ((20,'FFFFFF'),(220,'243040')):
            back=np.array(rgb(bg),dtype=float)
            for j,row in enumerate(values):
                for i,a in enumerate(row):
                    x=round((left+30+40*i)*pix.width/420);y=round((50+20*j)*pix.height/160)
                    seen=np.median(ar[y-2:y+3,x-2:x+3],axis=(0,1))
                    assert np.max(np.abs(seen-(fg*a+back*(1-a))))<=3
