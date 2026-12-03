# SPDX-License-Identifier: MIT
"""Bounded affine-grid isosurfaces from single-scalar Cube data.

This module extracts an existing scalar field; it does not solve, smooth,
rescale, or perturb it. The output is a triangle mesh for a fixed-view drawing,
not a solid model or evidence that the input is a qualified calculation.
"""
from dataclasses import dataclass
from fractions import Fraction
from itertools import permutations
from math import isfinite
from numbers import Real
from types import MappingProxyType

from cube_data import CubeData
from drawingml import finite_numbers
from spatial_geometry import Mesh


@dataclass(frozen=True)
class IsosurfaceMesh(Mesh):
    """Validated ``Mesh`` with immutable source and boundary-status metadata."""
    metadata: object

    def __post_init__(self):
        super().__post_init__()
        object.__setattr__(self,'metadata',MappingProxyType(dict(self.metadata)))


@dataclass(frozen=True)
class SignedIsosurfaces:
    """The positive superlevel and negative sublevel boundaries of one field.

    Signs label scalar values only; physical meaning comes from the source.
    Each member remains an independent mesh with its own boundary metadata.
    """
    positive: IsosurfaceMesh
    negative: IsosurfaceMesh

    def __post_init__(self):
        for mesh,sign,inside in ((self.positive,'positive','high'),(self.negative,'negative','low')):
            if not isinstance(mesh,IsosurfaceMesh):
                raise ValueError('signed surfaces must contain IsosurfaceMesh members')
            if mesh.metadata.get('signed_region')!=sign or mesh.metadata.get('inside')!=inside:
                raise ValueError('signed surface members have inconsistent sign or inside metadata')
        level=self.positive.metadata.get('level')
        if (isinstance(level,bool) or not isinstance(level,Real) or not isfinite(level)
                or level<=0 or self.negative.metadata.get('level')!=-level):
            raise ValueError('signed surface levels must be equal positive/negative magnitudes')
        for key in ('source_name','source_sha256','source_units','scalar_unit','counts','grid_vectors_angstrom'):
            if self.positive.metadata.get(key)!=self.negative.metadata.get(key):
                raise ValueError('signed surface members must share one Cube source and coordinate frame')
        if not set(self.positive.vertices).isdisjoint(self.negative.vertices):
            raise ValueError('different signed levels collapse to the same world-space vertex')

    @property
    def magnitude(self):
        return self.positive.metadata['level']

    @property
    def total_faces(self):
        return len(self.positive.faces)+len(self.negative.faces)

    @property
    def total_vertices(self):
        return len(self.positive.vertices)+len(self.negative.vertices)


def _budget(value,label):
    if isinstance(value,bool) or not isinstance(value,int) or value<1:
        raise ValueError(label+' must be a positive integer')
    return value


def _cell_tetrahedra(cube):
    nx,ny,nz=cube.counts
    plane=ny*nz
    for i in range(nx-1):
        for j in range(ny-1):
            for k in range(nz-1):
                for order in permutations((0,1,2)):
                    a=[0,0,0];coordinates=[(i,j,k)]
                    for axis in order[:2]:
                        a[axis]=1
                        coordinates.append((i+a[0],j+a[1],k+a[2]))
                    coordinates.append((i+1,j+1,k+1))
                    yield tuple(x*plane+y*nz+z for x,y,z in coordinates)


def _edge_key(a,b):
    return (a,b) if a<b else (b,a)


def _indices(node_id,cube):
    plane=cube.counts[1]*cube.counts[2]
    i,remainder=divmod(node_id,plane)
    j,k=divmod(remainder,cube.counts[2])
    return i,j,k


def _crossing_point(cube,key,level):
    a,b=key;va,vb=cube.values[a],cube.values[b]
    # Exact rational arithmetic on the input floats prevents an overflowing
    # vb-va and detects intersections which cannot survive float conversion.
    fraction=(Fraction(level)-Fraction(va))/(Fraction(vb)-Fraction(va))
    t=float(fraction)
    if not isfinite(t) or not 0<t<1:
        raise ValueError('isosurface crossing collapses at floating-point precision')
    ia,ib=_indices(a,cube),_indices(b,cube)
    index=tuple(left+(right-left)*t for left,right in zip(ia,ib))
    world=cube.index_to_world(index)
    finite_numbers(world,'isosurface vertex')
    return world,index


def _orientation(vertices,face,inside_center,outside_center):
    """Sign of world normal toward outside after common positive scaling."""
    points=tuple(vertices[index] for index in face)
    all_points=points+(inside_center,outside_center)
    scale=max((abs(value) for point in all_points for value in point),default=0) or 1
    a,b,c=tuple(tuple(value/scale for value in point) for point in points)
    inside=tuple(value/scale for value in inside_center)
    outside=tuple(value/scale for value in outside_center)
    u=tuple(y-x for x,y in zip(a,b));v=tuple(y-x for x,y in zip(a,c))
    normal=(u[1]*v[2]-u[2]*v[1],u[2]*v[0]-u[0]*v[2],u[0]*v[1]-u[1]*v[0])
    direction=tuple(y-x for x,y in zip(inside,outside))
    value=sum(x*y for x,y in zip(normal,direction))
    if not isfinite(value) or value==0:
        raise ValueError('isosurface contains a degenerate or unoriented triangle')
    return value


def _centroid(cube,node_ids):
    coordinates=tuple(_indices(node_id,cube) for node_id in node_ids)
    return cube.index_to_world(tuple(sum(point[axis]/len(coordinates) for point in coordinates)
                                     for axis in range(3)))


def _boundary_status(faces,index_vertices,cube):
    incidence={}
    for face in faces:
        for a,b in ((face[0],face[1]),(face[1],face[2]),(face[2],face[0])):
            edge=_edge_key(a,b);incidence[edge]=incidence.get(edge,0)+1
    if any(count>2 for count in incidence.values()):
        raise ValueError('isosurface has a non-manifold mesh edge')
    boundary=[]
    for edge,count in incidence.items():
        if count==1:
            first,second=(index_vertices[index] for index in edge)
            if not any((first[axis]==second[axis] and
                        first[axis] in (0,cube.counts[axis]-1)) for axis in range(3)):
                raise ValueError('isosurface has an interior boundary edge')
            boundary.append(edge)
    if not boundary and any(count!=2 for count in incidence.values()):
        raise ValueError('closed isosurface has invalid edge incidence')
    return ('truncated_at_volume_boundary' if boundary else 'closed_within_sampled_volume',len(boundary))


def _validate_extraction(cube,level,high_inside,max_faces,max_vertices):
    if not isinstance(cube,CubeData):raise ValueError('cube must be CubeData')
    if isinstance(level,bool) or not isinstance(level,Real):
        raise ValueError('level must be finite numeric data')
    try:level=float(level)
    except (ValueError,OverflowError):raise ValueError('level must be finite numeric data') from None
    if not isfinite(level):
        raise ValueError('level must be finite numeric data')
    if not isinstance(high_inside,bool):raise ValueError('high_inside must be bool')
    face_budget=_budget(max_faces,'max_faces');vertex_budget=_budget(max_vertices,'max_vertices')
    if min(cube.counts)<2:raise ValueError('isosurface extraction requires at least two samples on every axis')
    if any(value==level for value in cube.values):
        raise ValueError('exact-level Cube samples are unsupported; choose a scientifically justified level')
    return level,face_budget,vertex_budget


def _scan_isosurface(cube,level,high_inside,face_budget,vertex_budget):
    # First full pass counts every resulting triangle and unique crossing edge;
    # no vertex array, mesh face, or drawing object exists before this succeeds.
    edges=set();face_count=0
    for tetra in _cell_tetrahedra(cube):
        inside=tuple(node for node in tetra if (cube.values[node]>level)==high_inside)
        if not inside or len(inside)==4:continue
        outside=tuple(node for node in tetra if node not in inside)
        face_count+=1 if len(inside) in (1,3) else 2
        if face_count>face_budget:raise ValueError('isosurface exceeds face budget during pre-scan')
        for a in inside:
            for b in outside:
                edges.add(_edge_key(a,b))
                if len(edges)>vertex_budget:
                    raise ValueError('isosurface exceeds vertex budget during pre-scan')
    if not face_count or not edges:raise ValueError('requested level produces an empty isosurface')
    return edges,face_count


def _build_isosurface(cube,level,high_inside,edges,face_count,*,signed_region=None):
    vertices=[];index_vertices=[];vertex_ids={}
    for key in sorted(edges):
        point,index=_crossing_point(cube,key,level)
        vertex_ids[key]=len(vertices);vertices.append(point);index_vertices.append(index)
    if len(set(vertices))!=len(vertices):
        raise ValueError('distinct grid edges collapse to the same world-space vertex')

    faces=[]
    for tetra in _cell_tetrahedra(cube):
        inside=tuple(node for node in tetra if (cube.values[node]>level)==high_inside)
        if not inside or len(inside)==4:continue
        outside=tuple(node for node in tetra if node not in inside)
        def vertex(a,b):return vertex_ids[_edge_key(a,b)]
        if len(inside)==1:
            triangles=(tuple(vertex(inside[0],node) for node in outside),)
        elif len(inside)==3:
            triangles=(tuple(vertex(outside[0],node) for node in inside),)
        else:
            a,b=inside;c,d=outside
            polygon=(vertex(a,c),vertex(a,d),vertex(b,d),vertex(b,c))
            triangles=((polygon[0],polygon[1],polygon[2]),(polygon[0],polygon[2],polygon[3]))
        inside_center=_centroid(cube,inside);outside_center=_centroid(cube,outside)
        for triangle in triangles:
            if len(set(triangle))!=3:raise ValueError('isosurface triangle collapses at floating-point precision')
            direction=_orientation(vertices,triangle,inside_center,outside_center)
            faces.append(triangle if direction>0 else (triangle[0],triangle[2],triangle[1]))
    if len(faces)!=face_count:raise ValueError('isosurface pre-scan face count mismatch')
    status,boundary_count=_boundary_status(faces,index_vertices,cube)
    metadata={
        'boundary_status':status,
        'boundary_edges':boundary_count,
        'level':level,
        'inside':'high' if high_inside else 'low',
        'source_name':cube.source_name,
        'source_sha256':cube.source_sha256,
        'source_units':cube.source_units,
        'scalar_unit':cube.scalar_unit,
        'counts':cube.counts,
        'grid_vectors_angstrom':cube.grid_vectors,
        'method':'Freudenthal six-tetrahedron Marching Tetrahedra',
        'source_scope':'Extracted from supplied Cube values; not a qualified calculation result',
    }
    if signed_region is not None:metadata['signed_region']=signed_region
    return IsosurfaceMesh(tuple(vertices),tuple(faces),metadata)


def extract_isosurface(cube,level,*,high_inside=True,max_faces=100000,max_vertices=100000):
    """Extract one level from a bounded, single-scalar affine Cube grid.

    Six Freudenthal tetrahedra per grid cell share the same face diagonals.
    Intersections are deduplicated by global endpoint-node IDs, including face
    and body diagonals. Exact-level samples are rejected rather than perturbed.
    Output edge boundaries on the sampled volume are left open and recorded in
    ``mesh.metadata['boundary_status']``.
    """
    level,face_budget,vertex_budget=_validate_extraction(cube,level,high_inside,max_faces,max_vertices)
    edges,face_count=_scan_isosurface(cube,level,high_inside,face_budget,vertex_budget)
    return _build_isosurface(cube,level,high_inside,edges,face_count)


def extract_signed_isosurfaces(cube,magnitude,*,max_faces=100000,max_vertices=100000):
    """Extract boundaries at +/- a positive magnitude with a combined budget.

    Positive faces point out of values greater than +magnitude; negative faces
    point out of values less than -magnitude. Both pre-scans finish before any
    output vertex array or mesh is built. Both surfaces must be nonempty.
    """
    level,face_budget,vertex_budget=_validate_extraction(cube,magnitude,True,max_faces,max_vertices)
    if level<=0:raise ValueError('magnitude must be positive finite numeric data')
    _validate_extraction(cube,-level,False,max_faces,max_vertices)
    positive_edges,positive_count=_scan_isosurface(cube,level,True,face_budget,vertex_budget)
    negative_edges,negative_count=_scan_isosurface(cube,-level,False,
                            face_budget-positive_count,vertex_budget-len(positive_edges))
    positive=_build_isosurface(cube,level,True,positive_edges,positive_count,signed_region='positive')
    negative=_build_isosurface(cube,-level,False,negative_edges,negative_count,signed_region='negative')
    return SignedIsosurfaces(positive,negative)
