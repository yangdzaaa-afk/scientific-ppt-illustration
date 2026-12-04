# SPDX-License-Identifier: MIT
"""Three explicit structures and independent closed-solid ray / XML oracles."""
from dataclasses import replace
from math import cos,hypot,pi,radians,sin,sqrt
from pathlib import Path
import json
import sys

ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT/'scripts'),str(ROOT/'examples')]
from ball_stick_cases import cases as prior_cases,explicit,_transform,N
from ball_stick_scene import AtomDisplay,BallStickCamera,BallStickOptions
from cylinder_bonds import CylinderBondOptions


def cases():
    previous=prior_cases();water=previous[0]['structure']
    coordination=explicit('Declared separated coordination model',[
        ('S',(0,0,0)),('N',(-1.6,0,.5)),('N',(1.6,0,.5)),('O',(0,-1.6,-.4)),('O',(0,1.6,-.4)),
        ('C',(-1.2,-1.2,1.3)),('C',(1.2,1.2,1.3))],[(1,2,1),(1,3,1),(1,4,1),(1,5,1),(6,7,2)])
    # Three declared parallel strands, a crossing bond with separated 3D depth,
    # and an unbonded atom placed in front of their projected finite-width ink.
    lattice=explicit('Declared multiple connections and nonbonded spectator',[
        ('P',(-1.6,-.6,0)),('P',(1.6,.6,0)),('C',(-1.4,.8,-.7)),('C',(1.4,-.8,-.7)),
        ('O',(.15,.06,.65)),('N',(-1.5,1.6,.5)),('N',(1.5,1.6,.5))],[(1,2,3),(3,4,1),(6,7,2)])
    rows=[]
    for family,source,angles in (('water',water,((28,18),(73,-20))),('coordination',coordination,((13,15),(42,-16))),
                                 ('network',lattice,((0,8),(24,-12)))):
        for i,(az,el) in enumerate(angles,1):
            colors={'O':'D96E66','H':'E7ECF0','C':'657582','N':'537EB9','S':'CEAE54','P':'BD8B54'}
            radius={'O':.19,'H':.155,'C':.20,'N':.195,'S':.235,'P':.235}
            displays=tuple(AtomDisplay(a.index,radius[a.element],colors[a.element],'ceramic' if a.element in ('S','P') else 'matte-polymer') for a in source.atoms)
            options=CylinderBondOptions(radius=.034 if family!='water' else .032,multiple_spacing=1.42,color='718698')
            rows.append({'name':f'{family}-{i}','family':family,'structure':source,'displays':displays,'options':options,
                'camera':BallStickCamera(az,el,(865,330),155 if family=='water' else 82),
                'background':'F7F9FC' if i==1 else 'E4ECF2'})
    return rows


def metadata(shape):
    for node in shape.xpath('./p:nvSpPr/p:cNvPr//*/text() | ./p:nvGrpSpPr/p:cNvPr//*/text()',namespaces=N):
        try:
            value=json.loads(node)
            if isinstance(value,dict) and value.get('kind','').startswith('cylinder_bond'):return value
        except ValueError:pass
    return {}


def decode(xml):
    """Independent actual OOXML C/L decoder, including group transforms."""
    from lxml import etree
    from shapely.geometry import Polygon
    from shapely.ops import unary_union
    root=etree.fromstring(xml);found=[];cost=[0,0,0]
    def walk(node,outer=(1.,1.,0.,0.)):
        for sh in node:
            kind=sh.tag.rsplit('}',1)[-1]
            if kind not in ('sp','grpSp'):continue
            cost[0]+=1
            if kind=='grpSp':walk(sh,_transform(sh,outer));continue
            paths=sh.findall('p:spPr/a:custGeom/a:pathLst/a:path',N)
            cost[1]+=sum(len(p) for p in paths);cost[2]+=len(sh.findall('.//a:gs',N))
            meta=metadata(sh)
            if meta.get('kind')!='cylinder_bond_side':continue
            sx,sy,tx,ty=_transform(sh,outer);rings=[];current=[]
            for path in paths:
                w,h=float(path.get('w')),float(path.get('h'))
                def point(node):return ((tx+sx*float(node.get('x'))/w)/10160,(ty+sy*float(node.get('y'))/h)/10160)
                for cmd in path:
                    tag=cmd.tag.rsplit('}',1)[-1]
                    if tag in ('moveTo','lnTo'):current.append(point(cmd[0]))
                    elif tag=='cubicBezTo':
                        p0=current[-1];p1,p2,p3=tuple(point(n) for n in cmd)
                        # 64 samples per emitted C; exact extrema are separately
                        # checked by ray and boundary probes, no pixel claim.
                        for i in range(1,65):
                            t=i/64
                            current.append(tuple((1-t)**3*a+3*(1-t)**2*t*b+3*(1-t)*t*t*c+t**3*d for a,b,c,d in zip(p0,p1,p2,p3)))
                    elif tag=='close':rings.append(tuple(current));current=[]
                    else:raise AssertionError('unsupported saved path command')
            shells=[];holes=[]
            for ring in rings:
                signed=sum(x[0]*y[1]-y[0]*x[1] for x,y in zip(ring,ring[1:]+ring[:1]))
                (shells if signed>0 else holes).append(ring)
            polys=[]
            for shell in shells:
                p=Polygon(shell);inside=[r for r in holes if p.covers(Polygon(r).representative_point())]
                polys.append(Polygon(shell,inside))
            shape=unary_union(polys)
            gradient=sh.find('p:spPr/a:gradFill',N);lin=gradient.find('a:lin',N)
            stops=tuple((int(g.get('pos')),g[0].get('val'),int(g[0][0].get('val')) if len(g[0]) else 100000) for g in gradient.find('a:gsLst',N))
            found.append((meta,shape,{'angle':int(lin.get('ang')),'stops':stops,'viewport':(sx/10160,sy/10160,tx/10160,ty/10160)}))
    walk(root.find('p:cSld/p:spTree',N))
    return found,tuple(cost)


def ray_solid(start,end,radius,camera,point):
    """Independent world-space ray, solving the side quadratic and both discs."""
    right,down,view=source_basis(camera)
    origin=tuple(((point[0]-camera.origin[0])*right[j]+(point[1]-camera.origin[1])*down[j])/camera.scale for j in range(3))
    axis=tuple(b-a for a,b in zip(start,end));length=sqrt(sum(v*v for v in axis));axis=tuple(v/length for v in axis)
    w=tuple(o-a for o,a in zip(origin,start));wv=sum(a*b for a,b in zip(w,axis));dv=sum(a*b for a,b in zip(view,axis))
    radial_w=tuple(a-wv*b for a,b in zip(w,axis));radial_d=tuple(a-dv*b for a,b in zip(view,axis))
    qa=sum(v*v for v in radial_d);qb=2*sum(a*b for a,b in zip(radial_w,radial_d));qc=sum(v*v for v in radial_w)-radius*radius
    hits=[];disc=qb*qb-4*qa*qc
    if disc>=0 and qa>1e-14:
        for depth in ((-qb-sqrt(disc))/(2*qa),(-qb+sqrt(disc))/(2*qa)):
            t=wv+depth*dv
            if -1e-9<=t<=length+1e-9:hits.append(depth)
    if abs(dv)>1e-12:
        for t in (0.,length):
            depth=(t-wv)/dv;p=tuple(a+depth*b-t*c for a,b,c in zip(w,view,axis))
            if sum(v*v for v in p)<=radius*radius+1e-12:hits.append(depth)
    return max(hits)*camera.scale if hits else None


def source_basis(camera):
    a,e=radians(camera.azimuth),radians(camera.elevation)
    return ((cos(a),0.,-sin(a)),
        tuple(camera.screen_y_sign*v for v in (-sin(a)*sin(e),cos(e),-cos(a)*sin(e))),
        (sin(a)*cos(e),sin(e),cos(a)*cos(e)))


def source_projection(camera,point):
    values=tuple(sum(a*b for a,b in zip(point,axis))*camera.scale for axis in source_basis(camera))
    return (camera.origin[0]+values[0],camera.origin[1]+values[1],values[2])


def source_solids(plan):
    """Rebuild strand axes/radii/offsets from source topology, never producer IR."""
    right,down,view=source_basis(plan.camera);atoms={a.index:a.position for a in plan.structure.atoms};result={}
    for bond in plan.structure.bonds:
        a=source_projection(plan.camera,atoms[bond.a]);b=source_projection(plan.camera,atoms[bond.b]);dx,dy=b[0]-a[0],b[1]-a[1];length=hypot(dx,dy)
        normal=tuple((-dy*right[j]+dx*down[j])/length for j in range(3))
        for strand in range(bond.order):
            offset=(strand-(bond.order-1)/2)*2*plan.options.radius*plan.options.multiple_spacing
            shift=tuple(v*offset for v in normal)
            result[bond.index,strand]={'start':tuple(a+b for a,b in zip(atoms[bond.a],shift)),
                'end':tuple(a+b for a,b in zip(atoms[bond.b],shift)),'radius':plan.options.radius,'offset':shift,'endpoints':(bond.a,bond.b)}
    return result


def final_xml_oracle(xml,plan,*,step=2.,boundary_band=.09):
    """Independent source-world rays versus actual native visible ink.

    Sampling and boundary exclusions are measured evidence, not a universal
    topology/Hausdorff bound or an Office interpolation calibration.
    """
    from shapely.geometry import Point
    decoded,cost=decode(xml);by={(m['bond_identity'],m['strand']):(m,p,f) for m,p,f in decoded};solids=source_solids(plan)
    display={d.identity:d for d in plan.displays}
    atoms=tuple((a.index,source_projection(plan.camera,a.position),display[a.index].radius) for a in plan.structure.atoms)
    errors=[];samples=wrong=excluded=0;boundaries=[];colors=0;rgb_error=0.;source_residual=0.
    expected_keys={(c.bond_identity,c.strand) for c in plan.cylinders if c.commands}
    if set(by)!=expected_keys or len(by)!=len(decoded):errors.append('unknown/duplicate/missing native cylinder identity')
    for c in plan.cylinders:
        key=(c.bond_identity,c.strand)
        if not c.commands:
            if key in by:errors.append('unexpected empty cylinder')
            continue
        if key not in by:errors.append('missing cylinder');continue
        meta,ink,fill=by[key];solid=solids[key]
        residual=max(abs(a-b) for key_name in ('start','end') for a,b in zip(meta['solid'][key_name],solid[key_name]))
        residual=max(residual,abs(meta['solid']['radius']-solid['radius']),*(abs(a-b) for a,b in zip(meta['offset_world'],solid['offset'])))
        source_residual=max(source_residual,residual)
        if meta['source_sha256']!=plan.structure.source_sha256 or residual>1e-12 or tuple(meta['endpoints'])!=solid['endpoints']:
            errors.append('scientific cylinder source mismatch')
        if fill['angle']!=c.fill.angle_units or fill['stops']!=tuple((p,rgb,100000) for p,rgb in c.fill.stops):errors.append('native color field mismatch')
        colors+=len(fill['stops'])
        # Independently recompute the declared world-normal visual shader and
        # decode the actual DrawingML angle/stations in its saved fill frame.
        # This is an encoded RGB model check, deliberately not Office pixels.
        direction=tuple(b-a for a,b in zip(solid['start'],solid['end']));ll=sqrt(sum(v*v for v in direction));direction=tuple(v/ll for v in direction)
        right,down,view=source_basis(plan.camera);h=sum(a*b for a,b in zip(direction,view));k=sqrt(1-h*h)
        projected=(sum(a*b for a,b in zip(direction,right)),sum(a*b for a,b in zip(direction,down)))
        n=(-projected[1]/k,projected[0]/k);nw=tuple(n[0]*right[j]+n[1]*down[j] for j in range(3));mw=tuple((view[j]-h*direction[j])/k for j in range(3))
        light=plan.options.light;ln=sqrt(sum(v*v for v in light));light=tuple(v/ln for v in light)
        half=tuple(a+b for a,b in zip(light,view));hn=sqrt(sum(v*v for v in half));half=tuple(v/hn for v in half) if hn>1e-12 else None
        base=tuple(int(plan.options.color[i:i+2],16) for i in (0,2,4));rough=plan.options.roughness
        angle=fill['angle']*pi/(180*60000);dx,dy=cos(angle),sin(angle);w,hh,x,y=fill['viewport'];extent=abs(dx*w)+abs(dy*hh)
        centre=source_projection(plan.camera,tuple((a+b)/2 for a,b in zip(solid['start'],solid['end'])))
        def encoded(t):
            t=max(0.,min(100000.,t*100000))
            for (p,a,alpha),(q,b,beta) in zip(fill['stops'],fill['stops'][1:]):
                if t<=q:
                    f=(t-p)/(q-p)
                    return tuple(int(a[i:i+2],16)+f*(int(b[i:i+2],16)-int(a[i:i+2],16)) for i in (0,2,4))
            return tuple(int(fill['stops'][-1][1][i:i+2],16) for i in (0,2,4))
        for i in range(257):
            q=-1+2*i/256;u=sqrt(max(0.,1-q*q));normal=tuple(q*a+u*b for a,b in zip(nw,mw))
            lambert=max(0.,sum(a*b for a,b in zip(normal,light)))
            spec=0. if half is None else max(0.,sum(a*b for a,b in zip(normal,half)))**(6+74*(1-rough)**2)
            expected=tuple(min(255,max(0,c*(.26+.72*lambert)+255*.42*(1-.55*rough)*spec)) for c in base)
            px=centre[0]+n[0]*q*solid['radius']*plan.camera.scale;py=centre[1]+n[1]*q*solid['radius']*plan.camera.scale
            native=encoded(.5+((px-x-w/2)*dx+(py-y-hh/2)*dy)/extent)
            rgb_error=max(rgb_error,max(abs(a-b) for a,b in zip(expected,native)))
        # Cover the full source projection, including any wrongly missing ink;
        # a shrunken corrupt native path must not shrink its own oracle domain.
        a=source_projection(plan.camera,solid['start']);b=source_projection(plan.camera,solid['end']);r=solid['radius']*plan.camera.scale
        x0,y0,x1,y1=min(a[0],b[0])-r,min(a[1],b[1])-r,max(a[0],b[0])+r,max(a[1],b[1])+r
        for i in range(int((x1-x0)/step)+2):
            for j in range(int((y1-y0)/step)+2):
                p=(x0+i*step,y0+j*step);point=Point(p)
                if point.distance(ink.boundary)<boundary_band:excluded+=1;continue
                hit=ray_solid(solid['start'],solid['end'],solid['radius'],plan.camera,p)
                expected=hit is not None
                margin=1e9
                if expected:
                    for identity,projected,radius in atoms:
                        x,y,z=projected;rr=(radius*plan.camera.scale)**2-(p[0]-x)**2-(p[1]-y)**2
                        if rr>=0:
                            front=z+sqrt(rr);margin=min(margin,abs(front-hit))
                            if front>hit+1e-8:expected=False
                    for other_key,other in solids.items():
                        if other_key==key:continue
                        front=ray_solid(other['start'],other['end'],other['radius'],plan.camera,p)
                        if front is not None:
                            margin=min(margin,abs(front-hit))
                            if front>hit+1e-8:expected=False
                if margin<boundary_band:excluded+=1;continue
                samples+=1
                if ink.covers(point)!=expected:wrong+=1
        # Native endpoint/midpoint samples against independent actual ray.
        for shell,holes in c.contour:
            for x,y in shell:
                if ink.boundary.distance(Point(x,y))>boundary_band:errors.append('saved contour changed');break
        boundaries.append({'bond':key,'native_bounds':ink.bounds,'area':ink.area})
    if wrong:errors.append('ray/native visibility mismatch')
    if rgb_error>8.:errors.append('encoded transverse color-model target exceeded')
    return {'errors':errors,'checked_samples':samples,'wrong_samples':wrong,'excluded_boundary_samples':excluded,
        'exclusion_band_px':boundary_band,'grid_step_px':step,'color_stations_checked':colors,'decoded_page_cost':cost,
        'native_cylinder_count':len(decoded),'boundaries':boundaries,'max_encoded_rgb_model_error':rgb_error,'max_source_world_residual':source_residual,
        'color_model_target':8.,'scope':'independent source ray / saved OOXML and normal/RGB model, not Office pixels'}
