# SPDX-License-Identifier: MIT
"""Real source structures; explicitly authored intersite connection selections.

These rods encode the provided table, not chemical-bond perception. The CIFs
contain no bond table. Radii are diagram controls; no atom is moved or rescaled
to evade the finite-cylinder domain.
"""
from dataclasses import asdict
from fractions import Fraction
from math import cos, radians, sin, sqrt
from pathlib import Path
import json
import re
import sys

ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT/'scripts'),str(ROOT/'examples')]
from periodic_symmetry import expand_cif
from periodic_structure import canonical
from periodic_solid import PeriodicBond, prepare_periodic_solid
from crystal_geometry import Supercell, MillerPlane, CrystalStyle
from cylinder_bonds import CylinderBondOptions
from spatial_geometry import Camera

SOURCE='Explicit author-selected intersite connections, not a source-CIF chemical bond assignment'


def cases():
    rows=[]
    families=(('nacl','r12-cod1000041-original.cif',
        [('Cl1@2',(0,0,0)),('Cl1@2',(-1,0,0)),('Cl1@3',(0,0,0)),('Cl1@3',(0,-1,0)),('Cl1@4',(0,0,0)),('Cl1@4',(0,0,-1))],
        (('Na',.24,'9F81C9','ceramic'),('Cl',.22,'52AA8A','matte-polymer')),
        ((22,18),(57,32)),(1,1,1)),
        ('quartz','r13-cod1011159-original.cif',
        [('O1@1',(0,0,0)),('O1@3',(0,0,-1)),('O1@4',(0,-1,0)),('O1@6',(0,-1,-1))],
        (('Si',.21,'C39863','ceramic'),('O',.18,'CB6C75','matte-polymer')),
        ((18,27),(62,16)),(1,0,1)))
    for family,filename,targets,display,angles,hkl in families:
        path=ROOT/'examples'/'data'/filename
        expanded=expand_cif(path.read_bytes(),source_name=filename,
            provenance=('COD '+('1000041; Abrahams & Bernstein (1965)' if family=='nacl' else '1011159; Machatschki (1936)'),
                        'Public-domain source CIF; original source symmetry retained'))
        atom='Na1@1' if family=='nacl' else 'Si1@1'
        bonds=tuple(PeriodicBond(f'{family}-vector-{i}',atom,b,shift,1,SOURCE) for i,(b,shift) in enumerate(targets,1))
        for i,(az,el) in enumerate(angles,1):
            camera=Camera(azimuth=az,elevation=el,origin=(385,380),scale=43 if family=='nacl' else 47)
            rows.append({'name':f'{family}-{i}','family':family,'source':path,'expanded':expanded,'cells':((0,0,0),),
                'bonds':bonds,'displays':display,'camera':camera,'supercell':Supercell((1,1,1)),
                'planes':(MillerPlane(hkl,1,'Miller reference','97ABCE',12),),
                'style':CrystalStyle(edge_color='A6B3BE',edge_width_pt=.55,annotation_origin=(34,520)),
                'options':CylinderBondOptions(radius=.035,color='718698'),
                'background':'FAFBFD' if i==1 else 'E8EFF5'})
    return rows


def prepare_case(case):
    return prepare_periodic_solid(case['expanded'],case['cells'],case['camera'],case['displays'],
        bonds=case['bonds'],boundary_policy='include_endpoints',supercell=case['supercell'],
        planes=case['planes'],style=case['style'],options=case['options'])


def independent_operator_oracle(expanded):
    """Independent exact source-string evaluator, no SymmOp or production ops.

    The grammar is the source subset +/- x,y,z plus integer rational constants.
    It is deliberately separate from Pymatgen's operation parser.
    """
    fields=json.loads(expanded.periodic.source_details)['fields'];source=json.loads(expanded.source_sites_json)
    actual={k:v for k,v in expanded.site_aliases};sites={s.identity:s for s in expanded.periodic.sites}
    def nominal(token): return Fraction(re.sub(r'\(\d+\)','',token))
    checked=0;worst=0.;errors=[]
    for site,row in zip([r['_atom_site_label'] for r in source],source):
        f={v:nominal(row['_atom_site_fract_'+v]) for v in 'xyz'}
        for oi,xyz in enumerate(expanded.operations,1):
            q=[]
            for expr in xyz.replace(' ','').split(','):
                value=Fraction(0)
                terms=re.findall(r'[+-]?[^+-]+',expr)
                if ''.join(terms)!=expr: raise AssertionError('oracle grammar')
                for term in terms:
                    sign=-1 if term.startswith('-') else 1;token=term.lstrip('+-')
                    value+=sign*(f[token] if token in f else Fraction(token))
                q.append(value)
            wraps=tuple(v.numerator//v.denominator for v in q);wrapped=tuple(float(v-n) for v,n in zip(q,wraps))
            hits=[(key,a) for key,aliases in actual.items() for a in aliases if a.source_site==site and a.operation_index==oi]
            if len(hits)!=1: errors.append('missing or duplicate source/op alias');continue
            key,alias=hits[0]
            residual=max(abs(a-b) for a,b in zip(wrapped,sites[key].fractional));worst=max(worst,residual)
            if alias.image_shift!=wraps or residual>1e-10: errors.append('operation/wrap/site mismatch')
            checked+=1
    return {'errors':errors,'source_operation_aliases':checked,'max_fractional_residual':worst,
        'scientific_count':len(sites),'source_fields_retained':len(fields)}


def pymatgen_reference(expanded):
    """Independent mature structure parser, with coordinate rounding disabled."""
    import warnings
    from pymatgen.io.cif import CifParser
    with warnings.catch_warnings(record=True) as notices:
        warnings.simplefilter('always')
        parser=CifParser.from_str(expanded.periodic.source_text,site_tolerance=1e-10,frac_tolerance=0)
        structure=parser.parse_structures(primitive=False)[0]
    target=[(s.element,s.fractional,s.occupancy) for s in expanded.periodic.sites]
    errors=[];residual=0.
    if len(structure)!=len(target): errors.append('independent structure site count')
    for ref in structure:
        matches=[]
        for element,f,occupancy in target:
            if len(ref.species)!=1 or ref.specie.symbol!=element:continue
            distance=max(abs((float(a)-b+.5)%1-.5) for a,b in zip(ref.frac_coords,f))
            if distance<1e-8 and abs(sum(ref.species.values())-occupancy)<1e-10:matches.append(distance)
        if len(matches)!=1: errors.append('independent species/occupancy/modulo-coordinate mismatch')
        else:residual=max(residual,matches[0])
    if abs(structure.volume-expanded.periodic.volume)>1e-8:errors.append('independent metric volume')
    return {'errors':errors,'sites':len(structure),'formula':structure.formula,'volume':structure.volume,
        'max_fractional_residual':residual,'parser_warnings':[str(w.message) for w in notices],
        'rounding':'frac_tolerance=0, primitive=False, source operation table'}


def saved_science_oracle(xml,plan):
    """Actual native atom frames, image identities and lattice/Miller paths.

    Reuses only an independent OOXML transform decoder from the old example;
    coordinate algebra below comes from CIF cell scalars and trig, not adapter
    projection, selection or CrystalGeometry preparation functions.
    """
    from ast import literal_eval
    from lxml import etree
    import numpy as np
    from ball_stick_cases import _transform,N
    root=etree.fromstring(xml);errors=[];atoms={};rods={};contexts=[];rootmeta=[];atom_order=[]
    def meta(node):
        for raw in node.xpath('./p:nvSpPr/p:cNvPr//*/text() | ./p:nvGrpSpPr/p:cNvPr//*/text()',namespaces=N):
            try:
                v=json.loads(raw)
                if isinstance(v,dict):return v
            except ValueError:pass
        return {}
    def walk(node,transform=(1.,1.,0.,0.),atom=None):
        for sh in node:
            kind=sh.tag.rsplit('}',1)[-1]
            if kind not in ('sp','grpSp'):continue
            m=meta(sh);xf=_transform(sh,transform)
            if m.get('kind')=='periodic_solid_v1':rootmeta.append(m)
            if kind=='grpSp':
                am=m if m.get('kind')=='cylinder_bond_atom' else atom
                if m.get('kind')=='cylinder_bond_atom':atom_order.append(m['identity'])
                walk(sh,xf,am);continue
            name=sh.find('p:nvSpPr/p:cNvPr',N).get('name')
            if atom is not None and name.endswith(' / base-00'):
                identity=atom['identity']
                if identity in atoms:errors.append('duplicate native sphere')
                atoms[identity]=(atom,((xf[2]+xf[0]/2)/10160,(xf[3]+xf[1]/2)/10160),abs(xf[0])/2/10160)
            if m.get('kind')=='cylinder_bond_side':
                if m['bond_identity'] in rods:errors.append('duplicate native rod')
                rods[m['bond_identity']]=m
            if m.get('role')=='periodic_context':
                points=[]
                for p in sh.findall('p:spPr/a:custGeom/a:pathLst/a:path',N):
                    for cmd in p:
                        for pt in cmd:
                            if pt.tag=='{'+N['a']+'}pt':points.append(((xf[2]+xf[0]*int(pt.get('x'))/int(p.get('w')))/10160,
                                (xf[3]+xf[1]*int(pt.get('y'))/int(p.get('h')))/10160))
                contexts.append((m,points))
    walk(root.find('p:cSld/p:spTree',N))
    fields=json.loads(plan.expanded.periodic.source_details)['fields']
    def v(key):return float(re.sub(r'\(\d+\)','',fields[key]))
    a,b,c=(v('_cell_length_'+x) for x in 'abc');al,be,ga=(radians(v('_cell_angle_'+x)) for x in ('alpha','beta','gamma'))
    cx=c*cos(be);cy=c*(cos(al)-cos(be)*cos(ga))/sin(ga)
    lattice=np.array(((a,0,0),(b*cos(ga),b*sin(ga),0),(cx,cy,sqrt(c*c-cx*cx-cy*cy))))
    az,el=radians(plan.camera.azimuth),radians(plan.camera.elevation)
    def project(p):
        x,y,z=p;return (plan.camera.origin[0]+plan.camera.scale*(x*cos(az)-z*sin(az)),
            plan.camera.origin[1]+plan.camera.scale*(x*sin(az)*sin(el)+z*cos(az)*sin(el)-y*cos(el)))
    siteby={s.identity:s for s in plan.expanded.periodic.sites};radius={r[0]:r[1] for r in plan.displays}
    maxworld=maxpage=maxradius=maxcontext=0.;expected_world={}
    expected={i:(identity,cell) for i,identity,cell in plan.selection.finite.source_mapping}
    if set(expected)!=set(atoms):errors.append('missing/extra native spheres')
    for index,(identity,cell) in expected.items():
        if index not in atoms:continue
        s=siteby[identity];world=np.array(tuple(x+n for x,n in zip(s.fractional,cell)))@lattice
        expected_world[index]=world
        m,center,r=atoms[index]
        residual=max(abs(x-y) for x,y in zip(world,m.get('world',(1e9,)*3)));maxworld=max(maxworld,residual)
        pe=max(abs(x-y) for x,y in zip(project(world),center));maxpage=max(maxpage,pe)
        radius_error=abs(r-radius[s.element]*plan.camera.scale);maxradius=max(maxradius,radius_error)
        if residual>1e-9 or pe>.002 or radius_error>.002 or m.get('periodic_site')!=identity or tuple(m.get('cell',()))!=cell or m.get('occupancy')!=s.occupancy:
            errors.append('native scientific sphere/frame/radius mismatch')
        if m.get('periodic_source_sha256')!=plan.expanded.periodic.source_sha256 or canonical(m.get('symmetry_aliases'))!=canonical([asdict(a) for a in dict(plan.expanded.site_aliases)[identity]]):
            errors.append('native sphere source operation aliases/SHA mismatch')
    view=np.array((sin(az)*cos(el),sin(el),cos(az)*cos(el)))
    order=sorted(expected_world,key=lambda k:(float(expected_world[k]@view),k))
    if atom_order!=order:errors.append('native sphere paint order differs from independent world depth')
    expected_rods={c.bond_identity for c in plan.cylinders.cylinders if c.commands}
    if set(rods)!=expected_rods:errors.append('missing/extra native periodic rods')
    for i,ends,aliases in plan.selection.bond_mapping:
        if i not in rods:continue
        m=rods[i]
        if canonical(m.get('periodic_endpoints'))!=canonical(ends) or canonical(m.get('caller_bonds'))!=canonical([asdict(b) for b in aliases]):errors.append('periodic rod image/source aliases mismatch')
    for m,points in contexts:
        prim=m['primitive'];role=prim['role']
        if role=='cell_edge':
            axis,cell=prim['key'].split(':',1);cell=literal_eval(cell);axis=int(axis)
            ends=(cell,tuple(x+(k==axis) for k,x in enumerate(cell)))
            reference=[project(np.array(f)@lattice) for f in ends]
            if len(points)!=2:errors.append('native lattice edge command shape');continue
            residual=max(abs(x-y) for p,q in zip(points,reference) for x,y in zip(p,q));maxcontext=max(maxcontext,residual)
            if residual>.002:errors.append('native lattice edge coordinates differ')
        elif role=='miller_section':
            from itertools import product
            plane=plan.planes[int(prim['key'])];intersections=[]
            for axis in range(3):
                other=[j for j in range(3) if j!=axis]
                for pair in product((0,1),repeat=2):
                    f=[float(v) for v in plan.supercell.start]
                    for j,t in zip(other,pair):f[j]+=t*plan.supercell.counts[j]
                    if plane.hkl[axis]:
                        f[axis]=(plane.offset-sum(plane.hkl[j]*f[j] for j in other))/plane.hkl[axis]
                        if not plan.supercell.start[axis]-1e-10<=f[axis]<=plan.supercell.end[axis]+1e-10:continue
                        candidates=[f]
                    elif abs(sum(plane.hkl[j]*f[j] for j in other)-plane.offset)<1e-10:
                        candidates=[f[:],f[:]];candidates[1][axis]=plan.supercell.end[axis]
                    else:continue
                    for point in candidates:
                        if not any(max(abs(a-b) for a,b in zip(point,p))<1e-10 for p in intersections):intersections.append(tuple(point))
            reference=[project(np.array(f)@lattice) for f in intersections]
            if len(points)!=len(reference):errors.append('Miller saved vertex count');continue
            residual=max(min(max(abs(x-y) for x,y in zip(p,q)) for q in reference) for p in points);maxcontext=max(maxcontext,residual)
            if residual>.002:errors.append('Miller independent plane/cell/native intersection differs')
    if len(rootmeta)!=1 or rootmeta[0].get('source_sha256')!=plan.expanded.periodic.source_sha256:errors.append('root periodic identity/source missing')
    return {'errors':errors,'native_atoms':len(atoms),'native_rods':len(rods),'context_paths':sum(bool(p) for m,p in contexts),
        'max_source_world_residual':maxworld,'max_atom_frame_residual_px':maxpage,'max_radius_residual_px':maxradius,
        'max_context_residual_px':maxcontext,'scope':'actual saved DrawingML and explicit source coordinates, no Office pixel or chemical-bond inference claim'}
