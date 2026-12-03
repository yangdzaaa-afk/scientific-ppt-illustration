# SPDX-License-Identifier: MIT
"""Explicit synthetic inputs and independent linear-algebra / native XML oracles.

Element strings below are example author inputs, not phase identifications.
No space group, bonding or experimentally observed structure is asserted.
"""
from itertools import combinations, product
from math import cos, sin, radians, sqrt, hypot

from crystal_geometry import Lattice, Supercell, BasisSite, MillerPlane, MillerSlice, DefectMarker, CrystalStyle
from spatial_geometry import Camera


def cases():
    basis=(BasisSite('s0','Si',(0,0,0),'427C9E',(6,2)),BasisSite('s1','O',(.35,.4,.45),'C77A61',(6,-24)))
    families=(
        ('cubic',Lattice((1,0,0),(0,1,0),(0,0,1),'model length'),Supercell((2,1,1)),(1,1,1),1.2,(1,0,1),(.45,1.1)),
        ('hexagonal',Lattice((1,0,0),(-.5,sqrt(3)/2,0),(0,0,1.45),'model length'),Supercell((2,1,1)),(1,1,0),1.3,(0,1,1),(.4,.9)),
        ('monoclinic',Lattice((1.15,0,0),(0,1.1,0),(-.35,0,1.3),'model length'),Supercell((1,2,1)),(-1,1,1),.6,(1,1,0),(.6,1.3)),
    )
    result=[]
    for family,lattice,cell,hkl,level,slice_hkl,levels in families:
        for variant in range(2):
            camera=Camera(azimuth=32 if variant==0 else -28,elevation=24 if variant==0 else 32,
                          origin=((180 if variant==0 else 760),365) if family!='monoclinic' else
                                 ((300 if variant==0 else 850),405),scale=120 if family!='monoclinic' else 75)
            result.append({'name':family+'-'+str(variant+1),'family':family,'variant':variant+1,'lattice':lattice,
                'basis':basis,'supercell':cell,'camera':camera,'reciprocal_two_pi':bool(variant),
                'planes':(MillerPlane(hkl,level,'section'),) if variant==0 else (),
                'slices':(MillerSlice(slice_hkl,*levels,'slice'),) if variant else (),
                'markers':(DefectMarker((.8,.7,.35),'declared location','note'),) if variant==0 else
                           (DefectMarker((.6,.65,.6),'symbol only','vacancy'),),
                'style':CrystalStyle(label_size_pt=9,atom_radius_px=5,label_offset=(6,-18),
                                     annotation_origin=(45 if variant==0 else 635,161))})
    return tuple(result)


def solve(matrix, rhs):
    """Independent partial-pivot Gaussian elimination; no production inverse."""
    rows=[list(map(float,row))+[float(value)] for row,value in zip(matrix,rhs)]
    for col in range(3):
        pivot=max(range(col,3),key=lambda i:abs(rows[i][col]))
        if abs(rows[pivot][col])<1e-12:return None
        rows[col],rows[pivot]=rows[pivot],rows[col]
        factor=rows[col][col];rows[col]=[x/factor for x in rows[col]]
        for i in range(3):
            if i!=col:
                factor=rows[i][col];rows[i]=[a-factor*b for a,b in zip(rows[i],rows[col])]
    return tuple(row[3] for row in rows)


def analytic_intersection(cell, plane):
    """Solve plane + pairs of six box-face equations (15 linear systems).

    This does not enumerate the production algorithm's twelve edges or use
    its interpolation, inverse, classification epsilon or vertex sorter.
    """
    constraints=[]
    for k in range(3):
        for value in (cell.start[k],cell.end[k]):
            constraints.append((tuple(float(i==k) for i in range(3)),value))
    points=[]
    for a,b in combinations(constraints,2):
        point=solve((plane.hkl,a[0],b[0]),(plane.offset,a[1],b[1]))
        if point is not None and all(lo-1e-9<=v<=hi+1e-9 for lo,v,hi in zip(cell.start,point,cell.end)):
            if all(hypot(*(x-y for x,y in zip(point,p)))>1e-8 for p in points):points.append(point)
    return tuple(points)


def world(lattice, f):
    return tuple(lattice.origin[k]+lattice.a[k]*f[0]+lattice.b[k]*f[1]+lattice.c[k]*f[2] for k in range(3))


def projection(camera, xyz):
    x,y,z=xyz;a=radians(camera.azimuth);e=radians(camera.elevation)
    return (camera.origin[0]+camera.scale*(x*cos(a)-z*sin(a)),
            camera.origin[1]+camera.scale*(x*sin(a)*sin(e)+z*cos(a)*sin(e)-y*cos(e)),
            x*sin(a)*cos(e)+z*cos(a)*cos(e)+y*sin(e))


def atom_oracle(case):
    result=[];cell=case['supercell']
    for ijk in product(*(range(s,s+n) for s,n in zip(cell.start,cell.counts))):
        for index,b in enumerate(case['basis']):
            f=tuple(ijk[k]+b.fractional[k] for k in range(3))
            xyz=world(case['lattice'],f);screen=projection(case['camera'],xyz)
            result.append((screen[2],index,ijk,f,xyz,screen,b))
    return tuple(sorted(result,key=lambda row:row[0]))


N={'a':'http://schemas.openxmlformats.org/drawingml/2006/main',
   'p':'http://schemas.openxmlformats.org/presentationml/2006/main'}


def _point_through_groups(shape, xy):
    result=xy
    for group in shape.iterancestors('{'+N['p']+'}grpSp'):
        tr=group.find('p:grpSpPr/a:xfrm',N)
        if tr is None:continue
        off=tr.find('a:off',N);ext=tr.find('a:ext',N);co=tr.find('a:chOff',N);ce=tr.find('a:chExt',N)
        result=tuple(float(off.get(k))+((v-float(co.get(k)))*float(ext.get(d))/float(ce.get(d)))
                     for v,k,d in zip(result,('x','y'),('cx','cy')))
    return tuple(v/10160 for v in result)


def native_points(shape):
    tr=shape.find('p:spPr/a:xfrm',N);off=tr.find('a:off',N);ext=tr.find('a:ext',N)
    path=shape.find('p:spPr/a:custGeom/a:pathLst/a:path',N)
    result=[]
    for point in path.findall('.//a:pt',N):
        xy=tuple(float(off.get(k))+float(point.get(k))*float(ext.get(d))/float(path.get(p))
                 for k,d,p in (('x','cx','w'),('y','cy','h')))
        result.append(_point_through_groups(shape,xy))
    return tuple(result)


def ellipse_center(shape):
    tr=shape.find('p:spPr/a:xfrm',N)
    off=tr.find('a:off',N);ext=tr.find('a:ext',N)
    return _point_through_groups(shape,tuple(float(off.get(k))+float(ext.get(d))/2 for k,d in (('x','cx'),('y','cy'))))


def native_oracle(slide_xml, case):
    """Read final DrawingML, compare to source-only geometric expectations."""
    import ast
    from lxml import etree
    root=etree.fromstring(slide_xml);prefix=case['name']+' / '
    shapes={s.find('p:nvSpPr/p:cNvPr',N).get('name'):s for s in root.findall('.//p:sp',N)}
    own={k[len(prefix):]:v for k,v in shapes.items() if k.startswith(prefix)}
    atoms=atom_oracle(case);worst=0.;plane_vertices=0;edge_count=0
    for i,(_,index,ijk,f,xyz,screen,b) in enumerate(atoms):
        point=own['atom_point '+str(i)];actual=ellipse_center(point)
        worst=max(worst,hypot(actual[0]-screen[0],actual[1]-screen[1]))
        assert point.find('p:spPr/a:solidFill/a:srgbClr',N).get('val')==b.color
        text=''.join(own['atom_label '+str(i)].itertext())
        assert b.element+':'+b.label+' ['+','.join(map(str,ijk))+']' in text
    planes=list(case['planes'])
    for s in case['slices']:
        planes.extend((MillerPlane(s.hkl,s.lower,s.label+' lower',s.color,14),MillerPlane(s.hkl,s.upper,s.label+' upper',s.color,14)))
    for i,p in enumerate(planes):
        expected=tuple(projection(case['camera'],world(case['lattice'],f))[:2] for f in analytic_intersection(case['supercell'],p))
        actual=native_points(own['miller_section '+str(i)])
        assert len(actual)==len(expected)
        error=max(min(hypot(a[0]-b[0],a[1]-b[1]) for b in expected) for a in actual)
        worst=max(worst,error);plane_vertices+=len(expected)
        shape=own['miller_section '+str(i)];fill=shape.find('p:spPr/a:solidFill/a:srgbClr',N)
        assert fill.get('val')==p.color
        alpha=fill.find('a:alpha',N)
        assert (100000 if alpha is None else int(alpha.get('val')))==round(p.opacity*1000)
    for key,shape in own.items():
        if not key.startswith('cell_edge '):continue
        axis,a=key[len('cell_edge '):].split(':',1);axis=int(axis);a=ast.literal_eval(a)
        b=tuple(v+int(i==axis) for i,v in enumerate(a))
        expected=tuple(projection(case['camera'],world(case['lattice'],f))[:2] for f in (a,b))
        actual=native_points(shape);assert len(actual)==2
        worst=max(worst,max(hypot(x[0]-y[0],x[1]-y[1]) for x,y in zip(actual,expected)));edge_count+=1
    # Independently count unique unit-grid segments, including projected-zero
    # edges only when the declared view actually collapses them.
    cell=case['supercell'];expected_edges=sum(cell.counts[i]*(cell.counts[(i+1)%3]+1)*(cell.counts[(i+2)%3]+1) for i in range(3))
    assert edge_count==expected_edges
    assert worst<.002
    return {'atom_centers':len(atoms),'plane_vertices':plane_vertices,'unit_edges':edge_count,
            'max_native_displacement_px':worst,'source_coordinate_oracle':'pass',
            'element_labels_colors_alpha':'pass','note':'Source-only coordinates; no PowerPoint render evidence.'}
