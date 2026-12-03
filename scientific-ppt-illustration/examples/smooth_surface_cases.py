# SPDX-License-Identifier: MIT
"""Three complete conceptual diagrams, two variants, and independent oracles."""
from dataclasses import replace
from bisect import bisect_right
from math import sin,cos,pi,sqrt,hypot,ceil,acos,radians

from smooth_surface import RadiusTube,BentRibbon
from surface_shading import SurfaceStyle
from spatial_geometry import Camera,Mesh,MeshLayer,prepare_mesh_scene


def cases():
    result=[]
    for variant in (0,1):
        light=SurfaceStyle(light=(-.3,.65,1) if variant==0 else (.45,-.6,.8))
        tube=RadiusTube(10,(.78,.34,.34,.78) if variant==0 else (.78,.54,.30,.62))
        ribbon=BentRibbon(((-4.5,0,0),(-2.1,0,2.5 if variant==0 else 1.2),
            (1.6,0,-2 if variant==0 else .8),(4.5,0,.4)),1.35 if variant==0 else 1.65)
        result.extend((
          {'name':f'flow-channel-{variant+1}','kind':'flow','title':'Shaped channel / directed transport',
           'variant':'Symmetric constriction' if variant==0 else 'Asymmetric transition',
           'components':(('Channel body',tube,Camera(azimuth=0,elevation=0,origin=(590,300),scale=75),light),)},
          {'name':f'flexible-membrane-{variant+1}','kind':'membrane','title':'Flexible electrode / layered assembly',
           'variant':'S-shaped bend' if variant==0 else 'Low-curvature bridge',
           'components':(('Conductive sheet',ribbon,Camera(azimuth=8,elevation=25,origin=(580,235),scale=77),
                replace(light,base='C18F64')),
              ('Carrier sheet',replace(ribbon,width=ribbon.width*1.2),Camera(azimuth=8,elevation=25,origin=(580,395),scale=77),
                replace(light,base='91A5B1',specular=.04)))},
          {'name':f'filament-assembly-{variant+1}','kind':'fiber','title':'Aligned filaments / collector interface',
           'variant':'Uniform bundle' if variant==0 else 'Graded filament profile',
           'components':tuple((f'Filament {i+1}',RadiusTube(9,(.23,.25,.20,.23) if variant==0 else
                (.20+.025*i,.29,.16+.015*i,.22)),Camera(azimuth=0,elevation=0,origin=(580,225+85*i),scale=78),
                replace(light,base=('719CAC','80A4AC','6493A5')[i],specular=.08)) for i in range(3))}))
    return tuple(result)


def power(c,t):
    return c[0]+3*(c[1]-c[0])*t+3*(c[2]-2*c[1]+c[0])*t*t+(c[3]-3*c[2]+3*c[1]-c[0])*t*t*t


def derivative(c,t):return 3*(c[1]-c[0])+6*(c[2]-2*c[1]+c[0])*t+3*(c[3]-3*c[2]+3*c[1]-c[0])*t*t


def unit(v):return tuple(x/hypot(*v) for x in v)


def analytic(surface,t,v):
    """Independent power-basis position and differential normal, world space."""
    if isinstance(surface,RadiusTube):
        r=power(surface.radii,t);dr=derivative(surface.radii,t)/surface.length;x,y,z=surface.center
        return (x+surface.length*(t-.5),y+r*v,z+r*sqrt(max(0,1-v*v))),unit((-dr,v,sqrt(max(0,1-v*v))))
    controls=tuple(tuple(p[k] for p in surface.controls) for k in range(3))
    x,y,z=(power(c,t) for c in controls);dx,_,dz=(derivative(c,t) for c in controls)
    return (x,y+v*surface.width/2,z),unit((-dz,0,dx))


def projection(camera,p):
    a,e=radians(camera.azimuth),radians(camera.elevation);x,y,z=p
    return (camera.origin[0]+camera.scale*(x*cos(a)-z*sin(a)),
            camera.origin[1]+camera.scale*(x*sin(a)*sin(e)+z*cos(a)*sin(e)-y*cos(e)))


def lighting(normal,camera,style):
    base=tuple(int(style.base[i:i+2],16) for i in (0,2,4))
    if style.mode=='flat':return base
    a,e=radians(camera.azimuth),radians(camera.elevation);view=(sin(a)*cos(e),sin(e),cos(a)*cos(e))
    diffuse=max(0,sum(n*l for n,l in zip(normal,style.light)));intensity=style.ambient+(1-style.ambient)*diffuse
    h=tuple(l+v for l,v in zip(style.light,view));length=hypot(*h)
    spec=style.specular*(max(0,sum(n*x/length for n,x in zip(normal,h)))**style.shininess if length>1e-12 else 0)
    return tuple(c*intensity+(255-c*intensity)*spec for c in base)


def native_commands(shape):
    """Decode actual emitted custom path and EMU viewport, not plan rounding."""
    xfrm=shape._element.spPr.find('{http://schemas.openxmlformats.org/drawingml/2006/main}xfrm')
    off=xfrm.find('{http://schemas.openxmlformats.org/drawingml/2006/main}off')
    ext=xfrm.find('{http://schemas.openxmlformats.org/drawingml/2006/main}ext')
    x,y=int(off.get('x'))/10160,int(off.get('y'))/10160;w,h=int(ext.get('cx'))/10160,int(ext.get('cy'))/10160
    path=shape._element.xpath('.//a:custGeom/a:pathLst/a:path')[0];pw,ph=int(path.get('w')),int(path.get('h'))
    ops={'moveTo':'M','lnTo':'L','cubicBezTo':'C','quadBezTo':'Q','close':'Z'};commands=[]
    for row in path:
        points=tuple((x+int(p.get('x'))*w/pw,y+int(p.get('y'))*h/ph) for p in row)
        commands.append((ops[row.tag.split('}')[-1]],*sum(points,())))
    return tuple(commands),(x,y,w,h)


def native_gradient(shape):
    nodes=shape._element.xpath('./p:spPr/a:gradFill')
    if not nodes:
        color=shape._element.xpath('./p:spPr/a:solidFill/a:srgbClr')[0].get('val')
        return ((0.,tuple(int(color[i:i+2],16) for i in (0,2,4))),
                (1.,tuple(int(color[i:i+2],16) for i in (0,2,4)))),0
    fill=nodes[0];stops=[]
    for stop in fill.xpath('./a:gsLst/a:gs'):
        color=stop.xpath('./a:srgbClr')[0].get('val')
        stops.append((int(stop.get('pos'))/100000,tuple(int(color[i:i+2],16) for i in (0,2,4))))
    angle=int(fill.xpath('./a:lin')[0].get('ang'))/60000
    if angle not in (0,90):raise AssertionError('oracle only supports declared axis gradients')
    return tuple(stops),int(angle)


def gradient_at(native,p):
    viewport,stops,angle=native;x,y,w,h=viewport
    q=max(0.,min(1.,(p[0]-x)/w if angle==0 else (p[1]-y)/h))
    i=max(0,min(len(stops)-2,bisect_right(tuple(s[0] for s in stops),q)-1))
    a,ca=stops[i];b,cb=stops[i+1];v=(q-a)/(b-a)
    return tuple(c+v*(d-c) for c,d in zip(ca,cb))


def curve(row0,row,t):
    controls=(row0,*tuple(zip(row[1::2],row[2::2])))
    return tuple(power(tuple(p[k] for p in controls),t) for k in (0,1))


def dense_oracle(prepared,group,nt=257,nv=97):
    surface,camera,style=prepared.surface,prepared.camera,prepared.style
    decoded=[native_commands(shape) for shape in group.shapes]
    body=decoded[0][0];patches=[]
    for patch,shape,(_,viewport) in zip(prepared.patches,group.shapes,decoded):
        if patch.role.startswith('front-'):
            stops,angle=native_gradient(shape);patches.append((patch.interval,(viewport,stops,angle)))
    outline=shading=normal_error=mesh_chord=0.;samples=0
    ts=sorted({i/(nt-1) for i in range(nt)}|set(prepared.section_parameters)|{t for interval,_ in patches for t in interval})
    for t in ts:
        interval,native=next((i,n) for i,n in patches if i[0]-1e-14<=t<=i[1]+1e-14)
        for sign in (1,-1):
            p,n=analytic(surface,t,sign);expected=projection(camera,p)
            actual=curve(body[0][1:],body[1],t) if sign==1 else curve(body[2][1:],body[3],1-t)
            outline=max(outline,hypot(actual[0]-expected[0],actual[1]-expected[1]))
            sections=prepared.section_parameters;j=max(0,min(len(sections)-2,bisect_right(sections,t)-1))
            a,b=sections[j:j+2];pa=projection(camera,analytic(surface,a,sign)[0]);pb=projection(camera,analytic(surface,b,sign)[0]);u=(t-a)/(b-a)
            mesh_chord=max(mesh_chord,hypot(expected[0]-(pa[0]+u*(pb[0]-pa[0])),expected[1]-(pa[1]+u*(pb[1]-pa[1]))))
        for j in range(nv):
            v=cos(pi*j/(nv-1));point,n=analytic(surface,t,v);p=projection(camera,point)
            expected=lighting(n,camera,style);actual=gradient_at(native,p)
            shading=max(shading,max(abs(a-b) for a,b in zip(actual,expected)))
            normal_error=max(normal_error,hypot(*(a-b for a,b in zip(n,surface.normal(t,v)))))
            samples+=1
    seam=0.
    for (left,a),(right,b) in zip(patches,patches[1:]):
        for j in range(nv):
            point=projection(camera,analytic(surface,left[1],cos(pi*j/(nv-1)))[0])
            seam=max(seam,max(abs(x-y) for x,y in zip(gradient_at(a,point),gradient_at(b,point))))
    if outline>prepared.tolerance.screen_px or shading>prepared.tolerance.shade_rgb or seam>prepared.tolerance.seam_rgb:
        raise AssertionError(('dense oracle target not met',outline,shading,seam))
    return {'oracle':'independent power basis, analytic differential normals, separate camera equations; actual OOXML gradients/viewports',
        't_values':len(ts),'cross_section_values':nv,'shade_samples':samples,'native_outline_paired_error_measured_px':outline,
        'mesh_contour_chord_error_measured_px':mesh_chord,'RGB_shader_error_measured':shading,
        'RGB_seam_error_measured':seam,'max_normal_difference':normal_error,
        'limits':['dense samples are measured, not global bounds','RGB interpolation model is not a PowerPoint color-managed pixel measurement',
                  'geometry control displacement separately provides the cubic same-parameter bound','no hidden back surface/general visibility claim']}


def reference_mesh(prepared):
    surface=prepared.surface;sections=prepared.section_parameters;vertices=[];faces=[]
    if isinstance(surface,RadiusTube):
        radius=max(surface.radii)*prepared.camera.scale
        segments=max(16,4*ceil(pi/acos(max(-1.,1-prepared.tolerance.screen_px/(2*radius)))/4))
        if segments>256:raise ValueError('mesh comparison circle section budget exceeded')
        for t in sections:
            x,y,z=surface.center;r=power(surface.radii,t)
            vertices.extend((x+surface.length*(t-.5),y+r*cos(2*pi*j/segments),z+r*sin(2*pi*j/segments)) for j in range(segments))
        for i in range(len(sections)-1):
            for j in range(segments):
                k=(j+1)%segments;faces.append((i*segments+j,i*segments+k,(i+1)*segments+k,(i+1)*segments+j))
        circle_error=radius*(1-cos(pi/segments))
    else:
        segments=2
        for t in sections:vertices.extend(analytic(surface,t,v)[0] for v in (1,-1))
        faces=[(2*i,2*i+1,2*i+3,2*i+2) for i in range(len(sections)-1)];circle_error=0.
    if len(faces)>4000:raise ValueError('mesh comparison exceeds existing 4000 face cap')
    mesh=Mesh(tuple(vertices),tuple(faces));layer=MeshLayer('Analytic reference mesh',mesh,prepared.style.base)
    raw=prepare_mesh_scene((layer,),prepared.camera,ambient=1,seam_width=0)
    colored=[]
    for depth,name,index,commands,color in raw.faces:
        f=mesh.faces[index];a,b,c=(mesh.vertices[i] for i in f[:3]);u=tuple(y-x for x,y in zip(a,b));v=tuple(y-x for x,y in zip(a,c))
        n=unit((u[1]*v[2]-u[2]*v[1],u[2]*v[0]-u[0]*v[2],u[0]*v[1]-u[1]*v[0]))
        color=''.join(f'{max(0,min(255,round(v))):02X}' for v in lighting(n,prepared.camera,prepared.style))
        colored.append((depth,name,index,commands,color))
    return replace(raw,faces=tuple(colored)),{'source_vertices':len(vertices),'source_faces':len(faces),'circle_sections':segments,
        'axial_sections':len(sections),'circle_projected_chord_bound_px':circle_error,
        'native_shapes':raw.shape_count,'path_commands':raw.path_commands,
        'comparison':'same analytic surface and projected contour target; per-face constant samples of same declared shader',
        'limits':'finite faceted normal field; independent face viewports can have native microseams'}


def mesh_shader_oracle(prepared,mesh,cost):
    """Parameter-matched facet color comparison, not a raster visibility test."""
    colors={index:tuple(int(color[i:i+2],16) for i in (0,2,4)) for _,_,index,_,color in mesh.faces}
    sections=prepared.section_parameters;worst=0.;samples=0
    for i in range(129):
        t=i/128;axial=max(0,min(len(sections)-2,bisect_right(sections,t)-1))
        for j in range(65):
            v=cos(pi*j/64)
            if isinstance(prepared.surface,RadiusTube):
                n=cost['circle_sections'];angular=min(n//2-1,int(acos(v)/(2*pi)*n));index=axial*n+angular
            else:index=axial
            expected=lighting(analytic(prepared.surface,t,v)[1],prepared.camera,prepared.style)
            worst=max(worst,max(abs(a-b) for a,b in zip(expected,colors[index])));samples+=1
    return {'RGB_error_measured':worst,'samples':samples,
        'kind':'same source (t,theta/v) matched to per-face shader color; not Office raster pixels or a global bound'}
