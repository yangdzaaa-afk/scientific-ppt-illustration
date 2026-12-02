# SPDX-License-Identifier: MIT
"""Native fixed-view primitives for measured reference illustrations.

Screen coordinates are drawing landmarks, never claimed as atomic XYZ data.
Keep molecular topology, projected geometry and visual material separate.
"""
from __future__ import annotations

from dataclasses import dataclass
from math import atan2, degrees, hypot, isfinite, sin
import random

from pptx_primitives import U, color, el, gradient, radial_gradient


def blend(a,b,t):
    return ''.join(f'{round(int(a[i:i+2],16)*(1-t)+int(b[i:i+2],16)*t):02X}' for i in (0,2,4))


@dataclass(frozen=True)
class SphereAppearance:
    specular:float
    reflection_scale:float
    edge_mix:float
    shadow_opacity:float
    shadow_blur:float

    def validate(self):
        if not (0<=self.specular<=1 and 0<self.reflection_scale<=1 and
                0<=self.edge_mix<=1 and 0<=self.shadow_opacity<=1 and
                0<self.shadow_blur<=1):
            raise ValueError('sphere appearance values are out of range')


SPHERE_APPEARANCES={
    'atom':SphereAppearance(.84,.48,.30,.17,.18),
    'polished_surface':SphereAppearance(.98,.72,.24,.28,.24),
    'satin_surface':SphereAppearance(.50,.38,.20,.12,.34),
}


def sphere(canvas,name,x,y,r,base,*,opacity=100,gloss=True,
           shadow=True,specular=0.80,edge_mix=0.35,appearance=None):
    """Editable sphere with tunable specular strength and contact shadow."""
    if r<=0:
        raise ValueError('sphere radius must be positive')
    if appearance is not None:
        if isinstance(appearance,str):
            try:
                appearance=SPHERE_APPEARANCES[appearance]
            except KeyError as error:
                raise ValueError('unknown sphere appearance') from error
        if not isinstance(appearance,SphereAppearance):
            raise ValueError('appearance must be a known profile or SphereAppearance')
        appearance.validate()
        specular=appearance.specular;edge_mix=appearance.edge_mix
    if not 0<=opacity<=100 or not 0<=specular<=1 or not 0<=edge_mix<=1:
        raise ValueError('sphere appearance parameters must be in range')
    light=blend(base,'FFFFFF',.70)
    edge=blend(base,'1B1728',edge_mix)
    body=canvas.ellipse(name+' / sphere',x-r,y-r,2*r,2*r,
                   radial_gradient([(0,'FFFFFF',opacity),(8,light,opacity),
                                    (23,blend(base,'FFFFFF',.34),opacity),
                                    (47,base,opacity),(75,blend(base,'372936',.12),opacity),
                                    (100,edge,opacity)],(.30,.20)))
    if shadow:
        effects=body._element.spPr.find('{http://schemas.openxmlformats.org/drawingml/2006/main}effectLst')
        blur=appearance.shadow_blur if appearance else .18
        shadow_opacity=appearance.shadow_opacity if appearance else .17
        shadow_effect=el('outerShdw',blurRad=round(r*blur*U),dist=round(r*.10*U),
                         dir=45*60000,algn='ctr',rotWithShape='0')
        shadow_effect.append(color('403145',opacity*shadow_opacity));effects.append(shadow_effect)
    if gloss:
        highlight=appearance.reflection_scale if appearance else .42
        canvas.ellipse(name+' / reflection',x-r*.46,y-r*.58,r*highlight,r*highlight*.69,
                       radial_gradient([(0,'FFFFFF',opacity*specular),(25,'FFFFFF',opacity*.55*specular),
                                        (100,'FFFFFF',0)],(.4,.36)))


def rod(canvas,name,a,b,width,color='83858B',*,opacity=100):
    """A native path with a cross-axis gradient, suitable for a projected bond."""
    dx,dy=b[0]-a[0],b[1]-a[1]
    length=hypot(dx,dy)
    if length<=0 or width<=0:
        raise ValueError('rod length and width must be positive')
    nx,ny=-dy/length*width/2,dx/length*width/2
    commands=[('M',a[0]+nx,a[1]+ny),('L',b[0]+nx,b[1]+ny),
              ('L',b[0]-nx,b[1]-ny),('L',a[0]-nx,a[1]-ny),('Z',)]
    canvas.path(name,commands,gradient([(0,blend(color,'151515',.5),opacity),
                                       (32,color,opacity),(47,'FFFFFF',opacity),
                                       (65,color,opacity),(100,blend(color,'16111A',.4),opacity)],
                                      degrees(atan2(ny,nx))))


@dataclass(frozen=True)
class ProjectedAtom:
    element:str
    x:float
    y:float
    radius:float
    depth:float=0


ELEMENT_COLORS={'C':'858585','O':'F42625','N':'1C4DD5','H':'F0EFEF'}


def projected_molecule(canvas,name,atoms,bonds,*,origin=(0,0),scale=1,opacity=100,
                       depth_scale=0.0):
    """Draw an observed 2D pose, retaining explicit indexed bond topology."""
    if not atoms or not isfinite(scale) or scale<=0 or not 0<=opacity<=100 or not isfinite(depth_scale):
        raise ValueError('invalid projected molecular scale or opacity')
    for atom in atoms:
        if atom.element not in ELEMENT_COLORS or atom.radius<=0 or not all(
                isfinite(v) for v in (atom.x,atom.y,atom.radius,atom.depth,*origin)):
            raise ValueError('invalid projected atom')
    pairs=set()
    for a,b,order in bonds:
        if a==b or not 0<=a<len(atoms) or not 0<=b<len(atoms) or order not in (1,2,3):
            raise ValueError('invalid projected molecular bond')
        pair=tuple(sorted((a,b)))
        if pair in pairs:
            raise ValueError('duplicate projected molecular bond')
        pairs.add(pair)
    start=len(canvas.slide.shapes)
    points=[(origin[0]+a.x*scale,origin[1]+a.y*scale) for a in atoms]
    for index,(a,b,order) in enumerate(bonds):
        pa,pb=points[a],points[b]
        dx,dy=pb[0]-pa[0],pb[1]-pa[1]
        length=hypot(dx,dy) or 1
        nx,ny=-dy/length,dx/length
        width=(4.5 if 'H' in (atoms[a].element,atoms[b].element) else 6.5)*scale
        offsets={1:(0,),2:(-3.1*scale,3.1*scale),3:(-5.8*scale,0,5.8*scale)}[order]
        for k,offset in enumerate(offsets):
            rod(canvas,f'{name} / bond {index+1}.{k+1}',
                (pa[0]+nx*offset,pa[1]+ny*offset),
                (pb[0]+nx*offset,pb[1]+ny*offset),width,
                opacity=opacity)
    for index in sorted(range(len(atoms)),key=lambda i:atoms[i].depth):
        atom=atoms[index]
        apparent_radius=atom.radius*scale*max(.5,1+depth_scale*atom.depth)
        sphere(canvas,f'{name} / atom {index+1} {atom.element}',*points[index],
               apparent_radius,ELEMENT_COLORS[atom.element],opacity=opacity)
    children=list(canvas.slide.shapes)[start:]
    return canvas.group(name,children)


def packed_surface_rows(*,width,rows=8,seed=128):
    """Deterministic illustrative packing with depth scale and bounded disorder.

    The nonuniform heights are a schematic texture, not atomic lattice data.
    """
    rng=random.Random(seed)
    result=[]
    y=594.0
    for row in range(rows):
        radius=22.0*1.20**row
        pitch=radius*1.72
        x=-radius+(pitch*.5 if row%2 else 0)
        while x<width+radius:
            px=x+rng.uniform(-.22,.22)*radius
            mound=-25*sin(px/width*9.42477796)+75*(abs(px-width/2)/(width/2))**4
            py=y+mound+rng.uniform(-.52,.52)*radius
            result.append({'row':row,'x':px,'y':py,'radius':radius*rng.uniform(.85,1.15),
                           'tint':rng.uniform(-.11,.16)})
            x+=pitch
        y+=radius*1.22
    return sorted(result,key=lambda p:p['y'])


def contact_shadow(canvas,name,x,y,rx,ry,color_hex='5C3A22',opacity=24):
    """Soft native ellipse anchoring an adsorbate or object to a surface."""
    if min(rx,ry)<=0 or not 0<=opacity<=100:
        raise ValueError('contact shadow dimensions or opacity invalid')
    return canvas.ellipse(name,x-rx,y-ry,2*rx,2*ry,
                          radial_gradient([(0,color_hex,opacity),(55,color_hex,opacity*.55),
                                           (100,color_hex,0)],(.5,.5)))


def bezier_ribbon(canvas,name,points,*,tail_width,head_width=32,head_length=36,color='E877A4'):
    """Filled native ribbon with curved edges and a tapered arrowhead."""
    p0,p1,p2,p3=points
    def sample(t):
        q=1-t
        p=(q**3*p0[0]+3*q*q*t*p1[0]+3*q*t*t*p2[0]+t**3*p3[0],
           q**3*p0[1]+3*q*q*t*p1[1]+3*q*t*t*p2[1]+t**3*p3[1])
        d=(3*q*q*(p1[0]-p0[0])+6*q*t*(p2[0]-p1[0])+3*t*t*(p3[0]-p2[0]),
           3*q*q*(p1[1]-p0[1])+6*q*t*(p2[1]-p1[1])+3*t*t*(p3[1]-p2[1]))
        length=hypot(*d) or 1
        return p,(-d[1]/length,d[0]/length)
    # Reserve the last chord length for a proper filled arrow head.
    total=sum(hypot(sample(i/80)[0][0]-sample((i-1)/80)[0][0],
                    sample(i/80)[0][1]-sample((i-1)/80)[0][1]) for i in range(1,81))
    end=max(.55,1-head_length/total)
    upper=[];lower=[]
    for i in range(33):
        t=end*i/32;p,n=sample(t)
        w=tail_width*(.55+.45*t)
        upper.append((p[0]+n[0]*w/2,p[1]+n[1]*w/2))
        lower.append((p[0]-n[0]*w/2,p[1]-n[1]*w/2))
    p,n=sample(end)
    contour=upper+[(p[0]+n[0]*head_width/2,p[1]+n[1]*head_width/2),p3,
                   (p[0]-n[0]*head_width/2,p[1]-n[1]*head_width/2)]+list(reversed(lower))
    return canvas.path(name,[('M',*contour[0])]+[('L',*p) for p in contour[1:]]+[('Z',)],
                       gradient([(0,'FFE6F0',100),(35,color,100),(100,blend(color,'BD285C',.25),100)],90))
