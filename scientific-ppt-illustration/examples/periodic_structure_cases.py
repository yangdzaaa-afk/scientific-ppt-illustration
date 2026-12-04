# SPDX-License-Identifier: MIT
"""Three declared periodic sources and independent numeric / saved XML oracles."""
import argparse
from dataclasses import asdict
from hashlib import sha256
from itertools import product
import json
from math import cos,floor,isclose,radians,sin,sqrt
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'scripts'))
from periodic_structure import PeriodicStructure,parse_poscar,parse_cif

SKEW_POSCAR='''Package-authored skew selective concept; not a measured phase
2 1.5 1
1 0 0
.3 1.1 0
.2 .1 1.4
Si O
1 2
Selective dynamics
Cartesian
0 0 0 F F F
.35 .4 .5 T F T
1.2 -.1 .2 T T F
'''

PARTIAL_CIF='''# Package-authored partial occupancy and SU example, not experimental
data_partial_concept
_cell_length_a 4.00(2)
_cell_length_b 5.00(3)
_cell_length_c 6.00(4)
_cell_angle_alpha 90
_cell_angle_beta 105.0(2)
_cell_angle_gamma 90
_space_group_IT_number 1
_space_group_name_H-M_alt 'P 1'
loop_
_space_group_symop_operation_xyz
'x,y,z'
loop_
_atom_site_label
_atom_site_type_symbol
_atom_site_fract_x
_atom_site_fract_y
_atom_site_fract_z
_atom_site_occupancy
Na1 Na 0.125(2) 0.25(3) 0.50(1) 0.75(5)
Cl1 Cl 0.625(1) 0.75(2) 0.00(1) 1.00
O1 O 1.00(1) -0.125(2) 0.25(3) 0.50(2)
'''


def imported_sources():
    directory=ROOT/'examples/data';source=json.loads((directory/'r12-cod1000041-source.json').read_text())
    cod=parse_cif((directory/'r12-cod1000041-explicit-p1.cif').read_bytes(),source_name='COD1000041 explicit P1',
        provenance=(source['source_url'],source['license']['identifier'],source['license']['statement_quote'],
            'Original F m -3 m (225); full-cell P1 encoding derived by exact listed operations. Original SHA '+source['files']['raw_source']['sha256'],
            source['publication']['doi_url']))
    skew=parse_poscar(SKEW_POSCAR,source_name='package-authored skew POSCAR',provenance=('Explicit illustrative cell/site/motion constraints, not experimental or calculated material data.',))
    partial=parse_cif(PARTIAL_CIF,source_name='package-authored partial occupancy CIF',provenance=('Declared fractional site model and scalar uncertainty example, not experimental measurements.',))
    return {'cod-nacl':cod,'skew-selective':skew,'partial-p1':partial}


def load_sources(records_dir=None):
    if records_dir is None:return imported_sources()
    records_dir=Path(records_dir)
    sources={name:PeriodicStructure.from_record(json.loads((records_dir/(name+'.json')).read_text())) for name in ('cod-nacl','skew-selective','partial-p1')}
    # Snapshot is a transport, not a replacement for the bound source bytes.
    original=(ROOT/'examples/data/r12-cod1000041-explicit-p1.cif').read_bytes()
    if sources['cod-nacl'].source_sha256!=sha256(original).hexdigest():raise ValueError('source snapshot differs from packaged source')
    if sources['skew-selective'].source_text!=SKEW_POSCAR or sources['partial-p1'].source_text!=PARTIAL_CIF:raise ValueError('authored source snapshot changed')
    return sources


def cases(records_dir=None):
    from crystal_geometry import Supercell,MillerPlane,MillerSlice,CrystalStyle
    from spatial_geometry import Camera
    result=[]
    for family,structure in load_sources(records_dir).items():
        colors={s.element:{'Na':'8D6ABE','Cl':'42A86A','O':'D85D51','Si':'6C91BA'}[s.element] for s in structure.sites}
        for variant in (1,2):
            counts=(1,1,1) if variant==1 else (2,1,1)
            # Pixel scale changes display only; original lattice remains Å.
            camera=Camera(azimuth=32 if variant==1 else 57,elevation=22 if variant==1 else 32,
                origin=(480,380),scale=33 if family=='cod-nacl' else 52 if family=='skew-selective' else 30)
            plane=MillerPlane((1,1,1),1 if variant==1 else 1.4,'Miller (111) level','C58B39',20)
            style=CrystalStyle(atom_radius_px=5,label_size_pt=7,label_offset=(7,-15),annotation_origin=(58,110))
            result.append({'name':family+'-'+str(variant),'family':family,'structure':structure,'colors':colors,
                'supercell':Supercell(counts,start=(0,0,0)),'camera':camera,'planes':(plane,),
                'slices':(MillerSlice((0,0,1),.2,.6,'fractional z window'),) if variant==2 else (),
                'style':style})
    return result


def source_oracle(structure):
    """Independent determinant, unit, nominal coordinate and source syntax checks.

    Does not call lattice_geometry/world/fractional, or production parser math.
    CIF cell parameters and positions are decoded from the retained original
    scalar token table, which is separately cross-checked by parser tests.
    """
    a,b,c=structure.lattice;errors=[]
    det=a[0]*(b[1]*c[2]-b[2]*c[1])-a[1]*(b[0]*c[2]-b[2]*c[0])+a[2]*(b[0]*c[1]-b[1]*c[0])
    details=json.loads(structure.source_details)
    for site in structure.sites:
        expected=tuple(structure.origin[k]+a[k]*site.fractional[0]+b[k]*site.fractional[1]+c[k]*site.fractional[2] for k in range(3))
        if max(abs(x-y) for x,y in zip(expected,site.cartesian))>1e-9:errors.append('frac/cart mismatch')
    if structure.unit!='angstrom' or structure.pbc!=(True,True,True) or structure.origin!=(0.,0.,0.):errors.append('unit/PBC/source origin mismatch')
    if sha256(structure.source_text.encode()).hexdigest()!=structure.source_sha256:errors.append('source bytes mismatch')
    if structure.source_format=='cif1-p1':
        lengths=details['cell_parameters'][:3];alpha,beta,gamma=map(radians,details['cell_parameters'][3:])
        metric_volume=lengths[0]*lengths[1]*lengths[2]*sqrt(1+2*cos(alpha)*cos(beta)*cos(gamma)-cos(alpha)**2-cos(beta)**2-cos(gamma)**2)
        if abs(abs(det)-metric_volume)>1e-9:errors.append('CIF metric volume mismatch')
    else:
        raw=details['raw_lattice'];factors=details['effective_cartesian_scale']
        expected=tuple(tuple(v*factors[k] for k,v in enumerate(row)) for row in raw)
        if expected!=structure.lattice:errors.append('POSCAR axis scaling mismatch')
    return {'errors':errors,'signed_determinant':det,'volume':abs(det),'sites':len(structure.sites),
        'source_sha256':structure.source_sha256,'unit':structure.unit,'symmetry':structure.symmetry,
        'occupancy_sum':sum(s.occupancy for s in structure.sites),
        'uncertainty':'nominal scalar and independent metric checks; no covariance propagation'}


N={'p':'http://schemas.openxmlformats.org/presentationml/2006/main','a':'http://schemas.openxmlformats.org/drawingml/2006/main'}


def metadata(shape):
    for path in ('p:nvSpPr/p:cNvPr/a:extLst/a:ext','p:nvGrpSpPr/p:cNvPr/a:extLst/a:ext'):
        for extension in shape.findall(path,N):
            for node in extension:
                if node.tag.rsplit('}',1)[-1]=='metadata' and node.text:return json.loads(node.text)
    return {}


def saved_xml_oracle(xml,case):
    """Decode actual OOXML coordinates and retained scientific source identity."""
    from lxml import etree
    root=etree.fromstring(xml);errors=[];source=case['structure'];camera=case['camera'];rows=[];sections=[];edges=[];saved_group=None
    def walk(node,transform=(1.,1.,0.,0.)):
        nonlocal saved_group
        sx,sy,tx,ty=transform
        for sh in node:
            if sh.tag=='{'+N['p']+'}grpSp':
                m=metadata(sh)
                if m.get('role')=='periodic_structure':saved_group=m
                t=sh.find('p:grpSpPr/a:xfrm',N);off=t.find('a:off',N);ext=t.find('a:ext',N);co=t.find('a:chOff',N);ce=t.find('a:chExt',N)
                fx=float(ext.get('cx'))/float(ce.get('cx'));fy=float(ext.get('cy'))/float(ce.get('cy'))
                if any(t.get(k) not in (None,'0') for k in ('rot','flipH','flipV')):errors.append('unsupported saved transform')
                walk(sh,(sx*fx,sy*fy,tx+sx*(float(off.get('x'))-fx*float(co.get('x'))),ty+sy*(float(off.get('y'))-fy*float(co.get('y')))))
            elif sh.tag=='{'+N['p']+'}sp':
                m=metadata(sh);role=m.get('role');t=sh.find('p:spPr/a:xfrm',N)
                if t is None:continue
                off=t.find('a:off',N);ext=t.find('a:ext',N);ox,oy=tx+sx*float(off.get('x')),ty+sy*float(off.get('y'))
                ex,ey=sx*float(ext.get('cx')),sy*float(ext.get('cy'))
                if role=='atom_point':rows.append((m,((ox+ex/2)/10160,(oy+ey/2)/10160)))
                if role in ('cell_edge','miller_section'):
                    points=[]
                    for path in sh.findall('p:spPr/a:custGeom/a:pathLst/a:path',N):
                        w,h=float(path.get('w')),float(path.get('h'))
                        for pt in path.findall('.//a:pt',N):points.append(((ox+ex*float(pt.get('x'))/w)/10160,(oy+ey*float(pt.get('y'))/h)/10160))
                    (sections if role=='miller_section' else edges).append((m,points))
    walk(root.find('p:cSld/p:spTree',N))
    if saved_group is None:errors.append('missing periodic group')
    elif saved_group.get('periodic_structure')!=source.record():errors.append('saved complete scientific record differs')
    az,el=radians(camera.azimuth),radians(camera.elevation)
    def project(world):
        x,y,z=world
        return (camera.origin[0]+camera.scale*(x*cos(az)-z*sin(az)),
                camera.origin[1]+camera.scale*(x*sin(az)*sin(el)+z*cos(az)*sin(el)-y*cos(el)))
    expected={};cell=case['supercell']
    for offset in product(*(range(s,s+n) for s,n in zip(cell.start,cell.counts))):
        for site in source.sites:
            f=tuple(v-floor(v)+k for v,k in zip(site.fractional,offset))
            world=tuple(source.origin[j]+sum(f[i]*source.lattice[i][j] for i in range(3)) for j in range(3))
            expected[(site.identity,tuple(offset))]=(site,world,project(world))
    seen=set();max_displacement=0.
    for m,actual in rows:
        key=(m.get('periodic_site'),tuple(m.get('cell',())))
        if key not in expected or key in seen:errors.append('extra/duplicate saved site');continue
        seen.add(key);site,world,screen=expected[key]
        max_displacement=max(max_displacement,max(abs(x-y) for x,y in zip(actual,screen)))
        if max(abs(x-y) for x,y in zip(actual,screen))>.002:errors.append('saved point glyph moved')
        if m.get('source_site')!=json.loads(json.dumps(asdict(site))) or m.get('source_sha256')!=source.source_sha256:errors.append('source occupancy/SU/flags/identity differs')
        if m.get('pbc')!=list(source.pbc) or m.get('unit')!=source.unit or len(m.get('world',()))!=3 or any(abs(a-b)>1e-9 for a,b in zip(m.get('world',()),world)):errors.append('saved world/unit/PBC differs')
    if seen!=set(expected):errors.append('missing saved periodic replicas')
    edge_expected={}
    for axis in range(3):
        ranges=[range(s,s+n+(0 if k==axis else 1)) for k,(s,n) in enumerate(zip(cell.start,cell.counts))]
        for f0 in product(*ranges):
            f1=tuple(v+(i==axis) for i,v in enumerate(f0));screen=[]
            for f in (f0,f1):screen.append(project(tuple(source.origin[j]+sum(f[i]*source.lattice[i][j] for i in range(3)) for j in range(3))))
            if sum((a-b)**2 for a,b in zip(*screen))>=.002**2:edge_expected[f'{axis}:{f0}']=screen
    edge_seen=set()
    for m,points in edges:
        key=m.get('crystal_key')
        if key not in edge_expected or key in edge_seen or len(points)!=2:errors.append('extra/duplicate/malformed saved cell edge');continue
        edge_seen.add(key)
        if any(abs(a-b)>.002 for actual,wanted in zip(points,edge_expected[key]) for a,b in zip(actual,wanted)):errors.append('saved cell edge differs from source lattice')
    if edge_seen!=set(edge_expected):errors.append('missing saved source cell edge')
    # Projection is rank two. Independently recover the fractional plane from
    # page points PLUS declared Miller equation, then test closed supercell.
    import numpy as np
    right=np.array((cos(az),0.,-sin(az)));down=np.array((sin(az)*sin(el),-cos(el),cos(az)*sin(el)))
    matrix=np.array(source.lattice)
    for m,points in sections:
        hkl=np.array(m['hkl']);offset=m['offset'];A=np.vstack((matrix@right,matrix@down,hkl))
        if abs(np.linalg.det(A))<1e-8:continue
        for x,y in points:
            rhs=np.array(((x-camera.origin[0])/camera.scale,(y-camera.origin[1])/camera.scale,offset))
            f=np.linalg.solve(A,rhs)
            if any(v<s-1e-3 or v>s+n+1e-3 for v,s,n in zip(f,cell.start,cell.counts)):errors.append('Miller path outside declared cell')
            if min(abs(v-s) for v,s in zip(f,cell.start))>1e-3 and min(abs(v-s-n) for v,s,n in zip(f,cell.start,cell.counts))>1e-3:errors.append('Miller vertex not on cell boundary')
    if len(sections)!=len(case.get('planes',()))+2*len(case.get('slices',())):errors.append('saved Miller section count differs')
    commands=sum(len(path) for path in root.findall('.//a:custGeom/a:pathLst/a:path',N))
    return {'errors':errors,'point_glyphs':len(rows),'cell_edges':len(edges),'sections':len(sections),
        'max_point_displacement_px':max_displacement,'actual_path_commands':commands,
        'scope':'independent source replication/projection and saved native coordinates/complete scientific fields; no PowerPoint rendering'}


def coordinated_xml_oracle(xml,crystal,expected_texts):
    """Independent saved-text/ink oracle for caller-controlled example labels.

    Production layout/routing is not called by this verifier. Actual native
    text frames and grid ink are decoded by the existing R10 oracle. Explicit
    site/axis/plane source dispositions and concise text are additionally checked
    here; no site or section geometry may move. This example has no leaders.
    """
    from crystal_annotation_cases import final_xml_oracle
    from lxml import etree
    result=final_xml_oracle(xml,crystal,strict=True);actual={}
    for shape in etree.fromstring(xml).findall('.//p:sp',N):
        m=metadata(shape);role=m.get('role')
        if role in ('atom_label','basis_axis_label','plane_label'):
            key=role+':'+m.get('crystal_key','');value=''.join(shape.xpath('.//a:t/text()',namespaces=N))
            if key in actual:result['errors'].append(('duplicate_label_source',key))
            actual[key]=value
    if actual!=dict(expected_texts):result['errors'].append(('controlled_label_source_or_text_mismatch',))
    expected={p.role+':'+p.key for p in crystal.primitives if p.text}
    if set(actual)!=expected:result['errors'].append(('scientific_label_disposition_incomplete',))
    result['controlled_label_sources']=len(actual)
    result['scope']='independent actual OOXML text/grid/glyph frames plus explicit source label disposition; no full R10 automatic leader success claim'
    return result


def main(argv=None):
    parser=argparse.ArgumentParser();parser.add_argument('--write-records',type=Path,required=True);args=parser.parse_args(argv)
    args.write_records.mkdir(parents=True,exist_ok=False)
    for name,source in imported_sources().items():
        result=source_oracle(source)
        if result['errors']:raise AssertionError(result)
        with (args.write_records/(name+'.json')).open('x') as stream:json.dump(source.record(),stream,indent=2,ensure_ascii=False,allow_nan=False)
        print(name,result)


if __name__=='__main__':main()
