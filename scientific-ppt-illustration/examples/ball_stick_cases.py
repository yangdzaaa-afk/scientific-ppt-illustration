# SPDX-License-Identifier: MIT
"""Explicit structures, six fixed views and an independent saved-XML oracle.

The oracle uses ray equations and decoded actual paths, never production
visibility masks. Grid counts are measured checks, not Hausdorff certification.
"""
from dataclasses import asdict
from hashlib import sha256
import json
from math import cos, hypot, radians, sin, sqrt
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'scripts'))
from structure_data import parse_xyz, read_xyz
from ball_stick_scene import AtomDisplay,BallStickCamera,BallStickOptions

COLORS={'O':'E9534B','H':'F3F5F6','C':'6D747C','N':'386DC2','S':'E2C44C','P':'E59A3A'}
RADII={'O':.73,'H':.60,'C':.77,'N':.75,'S':.85,'P':.86}


def explicit(name,rows,bonds):
    text=str(len(rows))+'\n'+name+'; package-authored conceptual coordinates, not experimental\n'
    text+=''.join(element+' '+' '.join(str(v) for v in p)+'\n' for element,p in rows)
    return parse_xyz(text,bonds={'schema':'structure-bonds-v1','index_base':1,'name':name,
        'bonds':[dict(a=a,b=b,order=o) for a,b,o in bonds]},length_unit='angstrom',
        provenance=('Package-authored explicit conceptual geometry; no experimental claim; connections are caller declared.',))


def cases():
    provenance=json.loads((ROOT/'examples/data/r11-water-source.json').read_text())
    water=read_xyz(ROOT/'examples/data/r11-water.xyz',bonds_path=ROOT/'examples/data/r11-water-bonds.json',length_unit='angstrom',
        provenance=(provenance['source_url'],provenance['source_kind'],provenance['license'],provenance['license_url'],
            'Original retrieved text SHA256 '+sha256(provenance['original_text'].encode()).hexdigest()))
    coordination=explicit('Declared coordination model',[
        ('S',(0,0,0)),('N',(-1.6,0,.5)),('N',(1.6,0,.5)),('O',(0,-1.6,-.4)),('O',(0,1.6,-.4)),
        ('C',(-1.1,-1.1,.3)),('C',(1.1,1.1,.8))],[(1,2,1),(1,3,1),(1,4,1),(1,5,1),(6,7,2)])
    # Explicit lattice fragment plus a nonbonded surface site. A diagonal wide
    # ribbon passes behind that site; transverse points have different masks.
    lattice=explicit('Explicit lattice connections with spectator',[
        ('P',(-1.4,-.8,0)),('P',(1.4,.8,0)),('P',(-1.4,.8,-.5)),('P',(1.4,-.8,.8)),
        ('O',(0,.03,.65)),('C',(-1.7,1.6,-.8)),('C',(1.7,1.6,.5))],[(1,2,3),(3,4,1),(6,7,3)])
    rows=[]
    for family,source,angles in (('water',water,((28,18),(73,-20))),
                                 ('coordination',coordination,((13,15),(42,-16))),
                                 ('lattice',lattice,((0,8),(24,-12)))):
        for i,(az,el) in enumerate(angles,1):
            displays=tuple(AtomDisplay(a.index,RADII[a.element]*.26,COLORS[a.element],
                'ceramic' if a.element in ('S','P') else 'matte-polymer') for a in source.atoms)
            rows.append({'name':family+'-'+str(i),'family':family,'structure':source,
                'camera':BallStickCamera(az,el,(815,315),86 if family!='water' else 155),
                'displays':displays,'options':BallStickOptions(bond_width=.085 if family=='lattice' else .055,
                    multiple_spacing=1.4 if family!='lattice' else 1.35),
                'relation':('Database ideal H2O topology; coordinates unchanged; not a measured geometry' if family=='water' else
                    'Declared model with explicit connectors and a nonbonded spectator; no phase/coordination inference'),
                'publication':i==2})
    return rows


N={'p':'http://schemas.openxmlformats.org/presentationml/2006/main','a':'http://schemas.openxmlformats.org/drawingml/2006/main'}


def _metadata(shape):
    nodes=shape.xpath('./p:nvSpPr/p:cNvPr | ./p:nvGrpSpPr/p:cNvPr',namespaces=N)
    if not nodes:return {}
    # sphere emitter uses descr JSON, edit_native uses an ext metadata element.
    elements=shape.xpath('./p:nvSpPr/p:cNvPr//*/text() | ./p:nvGrpSpPr/p:cNvPr//*/text()',namespaces=N)
    for value in elements:
        try:
            parsed=json.loads(value)
            if isinstance(parsed,dict) and parsed.get('kind','').startswith('ball_stick'):return parsed
        except (ValueError,TypeError):pass
    try:return json.loads(nodes[0].get('descr','{}'))
    except ValueError:return {}


def _transform(shape,outer):
    """Decode actual OOXML group transforms; reject rotation/flip in this oracle."""
    t=shape.find('p:grpSpPr/a:xfrm',N) if shape.tag.endswith('grpSp') else shape.find('p:spPr/a:xfrm',N)
    if t is None:return outer
    if t.get('rot') not in (None,'0') or t.get('flipH') not in (None,'0'):raise ValueError('oracle only unrotated native paths')
    off=t.find('a:off',N);ext=t.find('a:ext',N)
    ox,oy=float(off.get('x')),float(off.get('y'));ex,ey=float(ext.get('cx')),float(ext.get('cy'))
    sx,sy,tx,ty=outer
    if shape.tag.endswith('grpSp'):
        co=t.find('a:chOff',N);ce=t.find('a:chExt',N)
        fx,fy=ex/float(ce.get('cx')),ey/float(ce.get('cy'))
        if t.get('flipV')=='1':
            oy+=ey;fy=-fy
        return sx*fx,sy*fy,tx+sx*(ox-fx*float(co.get('x'))),ty+sy*(oy-fy*float(co.get('y')))
    return sx*ex,sy*ey,tx+sx*ox,ty+sy*oy


def decode_ribbons(xml):
    """Independent linear path decoder; even shell/hole winding retained."""
    from lxml import etree
    from shapely.geometry import Polygon
    from shapely.ops import unary_union
    root=etree.fromstring(xml);found=[];atoms={};leaf_count=0;commands=0;stops=0
    def walk(node,transform=(1.,1.,0.,0.)):
        nonlocal leaf_count,commands,stops
        for shape in node:
            if shape.tag.endswith('grpSp'):
                meta=_metadata(shape)
                if meta.get('kind')=='ball_stick_atom':atoms[meta['identity']]=meta
                walk(shape,_transform(shape,transform))
            elif shape.tag.endswith('sp'):
                leaf_count+=1;stops+=len(shape.findall('.//a:gs',N));meta=_metadata(shape)
                paths=shape.findall('p:spPr/a:custGeom/a:pathLst/a:path',N)
                commands+=sum(len(p) for p in paths)
                if meta.get('kind')!='ball_stick_ribbon':continue
                sx,sy,tx,ty=_transform(shape,transform);rings=[];current=[]
                for path in paths:
                    w,h=float(path.get('w')),float(path.get('h'))
                    for cmd in path:
                        tag=cmd.tag.split('}')[-1]
                        if tag in ('moveTo','lnTo'):
                            if tag=='moveTo' and current:raise AssertionError('unclosed saved ribbon')
                            pt=cmd.find('a:pt',N);current.append(((tx+sx*float(pt.get('x'))/w)/10160,(ty+sy*float(pt.get('y'))/h)/10160))
                        elif tag=='close':rings.append(tuple(current));current=[]
                        else:raise AssertionError('unexpected saved ribbon command '+tag)
                if current:raise AssertionError('open ribbon')
                shells=[];holes=[]
                for ring in rings:
                    area=sum(a[0]*b[1]-b[0]*a[1] for a,b in zip(ring,ring[1:]+ring[:1]))/2
                    (shells if area>0 else holes).append(ring)
                result=[]
                for shell in shells:
                    poly=Polygon(shell);contained=[hole for hole in holes if poly.covers(Polygon(hole).representative_point())]
                    result.append(Polygon(shell,contained))
                found.append((meta,unary_union(result)))
    walk(root.find('p:cSld/p:spTree',N))
    return found,atoms,{'leaves':leaf_count,'commands':commands,'stops':stops}


def final_xml_oracle(xml,structure,camera,displays,options,*,step=3.):
    """Source-to-saved-path finite-area ray/depth oracle, independent of prepare.

    Excludes points near mathematical boundaries; records measured error and
    the exclusion band, not a global Hausdorff / topology correctness bound.
    """
    from shapely.geometry import Point,Polygon
    saved,atom_meta,cost=decode_ribbons(xml)
    by_key={(m['bond_identity'],m['strand']):(m,g) for m,g in saved};errors=[]
    az,el=radians(camera.azimuth),radians(camera.elevation)
    # Independent explicit formula, no BallStickCamera.project call.
    def project(p):
        x,y,z=p
        return (camera.origin[0]+camera.scale*(x*cos(az)-z*sin(az)),
                camera.origin[1]+camera.scale*camera.screen_y_sign*(-x*sin(az)*sin(el)+y*cos(el)-z*cos(az)*sin(el)),
                camera.scale*(x*sin(az)*cos(el)+y*sin(el)+z*cos(az)*cos(el)))
    atoms={a.index:(project(a.position),next(d.radius*camera.scale for d in displays if d.identity==a.index)) for a in structure.atoms}
    for a in structure.atoms:
        m=atom_meta.get(a.index)
        if m is None or tuple(m.get('world',()))!=a.position or m.get('source_sha256')!=structure.source_sha256:errors.append('saved atom identity/source/world differs')
    strips=[]
    for bond in structure.bonds:
        a,b=atoms[bond.a][0],atoms[bond.b][0];dx,dy=b[0]-a[0],b[1]-a[1];length=hypot(dx,dy);nx,ny=-dy/length,dx/length
        width=options.bond_width*camera.scale
        for strand in range(bond.order):
            offset=(strand-(bond.order-1)/2)*width*options.multiple_spacing
            corners=tuple((x+nx*s,y+ny*s) for x,y,s in ((a[0],a[1],offset-width/2),(b[0],b[1],offset-width/2),
                (b[0],b[1],offset+width/2),(a[0],a[1],offset+width/2)))
            strips.append((bond.index,strand,a,b,offset,width,nx,ny,Polygon(corners)))
    checked=hidden=wrong=boundary_skips=0;transverse_checks=0;max_saved_boundary_error=0.
    band=max(.12,options.chord_tolerance_px*3)
    for bond_index,strand,a,b,offset,width,nx,ny,polygon in strips:
        key=(bond_index,strand);saved_region=by_key.get(key,(None,Polygon()))[1]
        if key in by_key:
            meta=by_key[key][0]
            if meta.get('source_sha256')!=structure.source_sha256:errors.append('ribbon source differs')
            # Verify recorded 3D corners are the same source ribbon surface.
            right=(cos(az),0.,-sin(az));down=(-sin(az)*sin(el),cos(el),-cos(az)*sin(el));view=(sin(az)*cos(el),sin(el),cos(az)*cos(el))
            for x,y,z in meta['world_corners']:
                px,py,pz=project((x,y,z))
                if polygon.boundary.distance(Point(px,py))>.002:errors.append('world ribbon corner differs from source')
        dx,dy=b[0]-a[0],b[1]-a[1];length=hypot(dx,dy)
        # Exact transverse samples deliberately include both off-axis edges.
        for ti in range(1,max(3,int(length/step))):
            t=ti/max(3,int(length/step))
            for v in (-.43,-.2,0.,.2,.43):
                x,y=a[0]+dx*t+nx*(offset+width*v),a[1]+dy*t+ny*(offset+width*v)
                p=Point(x,y);z=a[2]+t*(b[2]-a[2]);near=False;occluded=False
                for (cx,cy,cz),r in atoms.values():
                    dist=hypot(x-cx,y-cy)
                    if abs(dist-r)<band:near=True
                    if dist<r:
                        front=cz+sqrt(max(0.,r*r-dist*dist))
                        if abs(front-z)<band:near=True
                        if front>z:occluded=True
                for oi,os,oa,ob,off,w,onx,ony,other in strips:
                    if (oi,os)==key:continue
                    if other.boundary.distance(p)<band:near=True
                    if other.covers(p):
                        odx,ody=ob[0]-oa[0],ob[1]-oa[1];ot=((x-oa[0])*odx+(y-oa[1])*ody)/(odx*odx+ody*ody)
                        oz=oa[2]+ot*(ob[2]-oa[2])
                        if abs(oz-z)<band:near=True
                        if oz>z:occluded=True
                if near:boundary_skips+=1;continue
                actual=saved_region.covers(p);expected=not occluded
                checked+=1;hidden+=occluded;transverse_checks+=v!=0
                if actual!=expected:wrong+=1
        # Measured boundary distance to exact sphere or ribbon edges; useful
        # diagnostics but no claim of exhaustive extremum/Hausdorff bound.
        for shell,holes in (() if saved_region.is_empty else [(tuple(saved_region.exterior.coords),())] if saved_region.geom_type=='Polygon' else
                           [(tuple(g.exterior.coords),()) for g in saved_region.geoms]):
            for x,y in shell:
                p=Point(x,y);t=((x-a[0])*dx+(y-a[1])*dy)/(length*length);z=a[2]+t*(b[2]-a[2])
                distances=[polygon.boundary.distance(p)]+[s[-1].boundary.distance(p) for s in strips if (s[0],s[1])!=key]
                for (cx,cy,cz),r in atoms.values():
                    dist=hypot(x-cx,y-cy)
                    if z<=cz:distances.append(abs(dist-r))
                    else:distances.append(abs(sqrt(dist*dist+(z-cz)**2)-r))
                max_saved_boundary_error=max(max_saved_boundary_error,min(distances))
    if wrong:errors.append(f'{wrong} finite-ink depth samples disagree')
    if len(atom_meta)!=len(atoms):errors.append('saved atom count differs')
    expected_keys={(s[0],s[1]) for s in strips}
    if set(by_key)-expected_keys:errors.append('extra saved bond identity')
    return {'errors':errors,'checked_samples':checked,'hidden_samples':hidden,'wrong_samples':wrong,
        'transverse_samples':transverse_checks,'boundary_excluded_samples':boundary_skips,'exclusion_band_px':band,
        'measured_saved_boundary_residual_px':max_saved_boundary_error,'actual_native':cost,
        'scope':'independent source projection, full transverse finite-ribbon ray depths and actual saved paths; sampled, not global Hausdorff; NOT cylinders'}
