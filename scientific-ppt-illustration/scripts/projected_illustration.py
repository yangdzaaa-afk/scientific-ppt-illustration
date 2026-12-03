# SPDX-License-Identifier: MIT
"""Native fixed-view primitives for measured reference illustrations.

Screen coordinates are drawing landmarks, never claimed as atomic XYZ data.
Keep molecular topology, projected geometry and visual material separate.
"""
from __future__ import annotations

from dataclasses import dataclass
from math import atan2, degrees, hypot, isfinite, sin, sqrt
import random

from pptx_primitives import U, color, el, gradient, native3d, radial_gradient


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


def native_metal_sphere(canvas,name,x,y,r,base,*,material='metal',
                        bevel_fraction=.42,camera='orthographicFront',
                        rotation=(15,330,0),light='threePt',direction='tl',
                        light_rotation=(0,0,25),shadow=True,shadow_opacity=28):
    """Editable PowerPoint 3D metal bead with a separate native contact shadow.

    The ellipse remains the editable base geometry. A zero extrusion with a
    diameter-relative curved top bevel supplies the rounded surface; the
    native material, camera and light rig remain independently inspectable in
    PowerPoint. The bevel ratio is a drawing recipe, not a measured material
    property. This is intended for isolated metal sites and packed particles,
    not colored molecular atoms whose 2D appearance is already controlled by
    ``sphere``.
    """
    if not (isfinite(r) and r>0):
        raise ValueError('native metal sphere radius must be positive and finite')
    if not (isfinite(bevel_fraction) and 0<bevel_fraction<=1):
        raise ValueError('bevel_fraction must be in (0, 1]')
    if not (0<=shadow_opacity<=100):
        raise ValueError('shadow_opacity must be in [0, 100]')
    children=[]
    if shadow:
        shadow_color=blend(base,'07101A',.74)
        children.append(contact_shadow(canvas,name+' / contact shadow',x,y+r*.68,
                                       r*.98,r*.38,shadow_color,shadow_opacity))
    body=canvas.ellipse(name+' / 3D body',x-r,y-r,2*r,2*r,base)
    # Canvas geometry is 90 logical px per inch, so 1 px maps to 0.8 pt.
    bevel_pt=2*r*.8*bevel_fraction
    native3d(body,depth=0,bevel_top=(bevel_pt,bevel_pt),bevel_bottom=(0,0),
             bevel_type='circle',material=material,camera=camera,rotation=rotation,
             light=light,direction=direction,light_rotation=light_rotation)
    children.append(body)
    return canvas.group(name,children)


def native_metal_cluster(canvas,name,cx,cy,cluster_radius,*,bead_radius=13.0,
                         base='AEBBC5',seed=611203,packing_ratio=1.52,
                         jitter_fraction=.045,material='metal',
                         camera='orthographicFront',rotation=(15,330,0),
                         light='threePt',direction='tl',
                         light_rotation=(0,0,25),contact_shadow_opacity=48):
    """Build an editable, fixed-seed 3D close-packed metal bead cluster.

    The packing is a lightly perturbed face-centred-cubic *illustration recipe*,
    not a crystallographic model or measured arrangement. Its 3D coordinates
    are orthographically projected into editable bead groups, which are painted
    from rear to front. Native PowerPoint bevel/material/light settings supply
    each sphere's surface appearance; screen projection and painter order supply
    the cluster silhouette and occlusion. Each bead can be selected separately
    inside the named cluster group.
    """
    values=(cx,cy,cluster_radius,bead_radius,packing_ratio,jitter_fraction,
            contact_shadow_opacity)
    if not all(isfinite(value) for value in values):
        raise ValueError('cluster parameters must be finite')
    if cluster_radius<=0 or bead_radius<=0 or packing_ratio<=0:
        raise ValueError('cluster and bead dimensions must be positive')
    if not 0<=jitter_fraction<=.12:
        raise ValueError('jitter_fraction must be in [0, .12]')
    if not 0<=contact_shadow_opacity<=100:
        raise ValueError('contact_shadow_opacity must be in [0, 100]')
    if len(base)!=6 or any(ch not in '0123456789abcdefABCDEF' for ch in base):
        raise ValueError('base must be a six-digit RGB color')

    start=len(canvas.slide.shapes)
    contact_shadow(canvas,name+' / cluster contact shadow',cx,
                   cy+cluster_radius*.90,cluster_radius*1.04,
                   cluster_radius*.22,blend(base,'07101A',.74),
                   contact_shadow_opacity)
    rng=random.Random(seed)
    lattice_step=bead_radius*packing_ratio
    extent=int(cluster_radius/lattice_step)+1
    atoms=[]
    for ix in range(-extent,extent+1):
        for iy in range(-extent,extent+1):
            for iz in range(-extent,extent+1):
                if (ix+iy+iz)%2:
                    continue
                jitter=lattice_step*jitter_fraction
                x3=ix*lattice_step+rng.uniform(-jitter,jitter)
                y3=iy*lattice_step+rng.uniform(-jitter,jitter)
                z3=iz*lattice_step+rng.uniform(-jitter,jitter)
                radial2=x3*x3+y3*y3+z3*z3
                if radial2>(cluster_radius-bead_radius*.52)**2:
                    continue
                # Camera azimuth 30 degrees, elevation 20 degrees. This is a
                # screen projection only; it does not encode measured XYZ.
                depth_az=-.5*x3+.8660254037844386*z3
                screen_x=.8660254037844386*x3+.5*z3
                screen_y=.9396926207859084*y3-.3420201433256687*depth_az
                camera_depth=.3420201433256687*y3+.9396926207859084*depth_az
                atoms.append((camera_depth,screen_x,screen_y,sqrt(radial2)))
    if not atoms:
        raise ValueError('cluster dimensions produce no beads')

    atoms.sort(key=lambda atom:atom[0])
    for index,(depth,xoff,yoff,radial) in enumerate(atoms):
        depth_fraction=(depth+cluster_radius)/(2*cluster_radius)
        peripheral=min(1,radial/cluster_radius)
        radius=bead_radius*rng.uniform(.97,1.03)
        tint=max(-.18,min(.18,(depth_fraction-.5)*.22-peripheral*.12+rng.uniform(-.035,.035)))
        shaded=blend(base,'FFFFFF',tint) if tint>=0 else blend(base,'18202C',-tint)
        native_metal_sphere(canvas,f'{name} / bead {index+1:03d}',cx+xoff,cy+yoff,
            radius,shaded,material=material,camera=camera,rotation=rotation,
            light=light,direction=direction,light_rotation=light_rotation,
            shadow=False)
    members=list(canvas.slide.shapes)[start:]
    return canvas.group(name,members)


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
