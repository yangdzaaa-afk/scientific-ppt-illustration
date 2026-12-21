# SPDX-License-Identifier: MIT
"""Bounded, single-scalar Gaussian Cube input with full affine grid geometry.

The parser preserves source values and provenance; it does not compute a
scientific field or infer its scalar units. World lengths use angstrom. Negative
grid counts require an explicit unit choice because Cube dialects disagree.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field, replace
from io import StringIO
from itertools import islice, product
from math import floor, fsum, hypot, isfinite
from pathlib import Path

BOHR_ANGSTROM=0.529177210903
_FLOAT=re.compile(r'[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eEdD][+-]?\d+)?\Z')
_INT=re.compile(r'[+-]?\d+\Z')


def _finite(value,label):
    try:
        result=float(value)
    except (TypeError,ValueError,OverflowError) as error:
        raise ValueError(label+' must be finite numeric data') from error
    if isinstance(value,bool) or not isfinite(result):
        raise ValueError(label+' must be finite numeric data')
    return result


def _triple(value,label):
    try:
        values=tuple(islice(iter(value),4))
    except TypeError as error:
        raise ValueError(label+' requires three coordinates') from error
    if len(values)!=3:
        raise ValueError(label+' requires three coordinates')
    return tuple(_finite(item,label) for item in values)


def _integer(value,label,minimum=0):
    if isinstance(value,bool) or not isinstance(value,int) or value<minimum:
        raise ValueError(label+f' must be an integer of at least {minimum}')
    return value


def _float_token(value,label):
    if not _FLOAT.fullmatch(value):
        raise ValueError('Invalid '+label+' numeric token: '+repr(value[:80]))
    return _finite(value.replace('D','E').replace('d','e'),label)


def _int_token(value,label):
    if not _INT.fullmatch(value):
        raise ValueError('Invalid '+label+' integer token')
    try:
        return int(value)
    except ValueError as error:
        raise ValueError('Invalid '+label+' integer token') from error


def _dot(a,b):
    try:
        return _finite(fsum(x*y for x,y in zip(a,b)),'affine result')
    except OverflowError as error:
        raise ValueError('Affine result exceeds finite numeric range') from error


def _cross(a,b):
    return (a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0])


def _inverse(vectors):
    lengths=tuple(hypot(*vector) for vector in vectors)
    if any(not isfinite(length) or length<=0 for length in lengths):
        raise ValueError('Grid vectors must have finite nonzero lengths')
    a,b,c=tuple(tuple(value/length for value in vector)
                for vector,length in zip(vectors,lengths))
    determinant=_dot(a,_cross(b,c))
    if abs(determinant)<1e-12:
        raise ValueError('Grid vectors are singular or numerically near dependent')
    return tuple(tuple(_finite(value/determinant/length,'inverse grid') for value in row)
                 for row,length in zip((_cross(b,c),_cross(c,a),_cross(a,b)),lengths))


@dataclass(frozen=True)
class CubeAtom:
    atomic_number:int
    nuclear_charge:float
    position:tuple
    source_position:tuple


@dataclass(frozen=True)
class Slice2D:
    """Local physical-distance axes, including an explicitly nonorthogonal frame.

    values[v_index][u_index]. basis_u/v are unit world vectors; u/v contain
    distances in angstrom. They must not be relabelled world X/Y for a skew grid.
    """
    axis:int
    index:int
    origin:tuple
    basis_u:tuple
    basis_v:tuple
    u:tuple
    v:tuple
    values:tuple
    grid_axes:tuple
    source_sha256:str
    scalar_unit:str|None=None
    coordinate_frame:str='local-physical-axes'

    @property
    def orthogonal(self):
        return abs(_dot(self.basis_u,self.basis_v))<=1e-10

    def world(self,u_distance,v_distance):
        u_distance=_finite(u_distance,'u distance');v_distance=_finite(v_distance,'v distance')
        return tuple(_finite(origin+u_distance*bu+v_distance*bv,'slice world coordinate')
                     for origin,bu,bv in zip(self.origin,self.basis_u,self.basis_v))

    def rectilinear_data(self):
        """Return local (u,v,values) only if those physical axes are orthogonal."""
        if not self.orthogonal:
            raise ValueError('Nonorthogonal slice requires its world origin and basis; not a rectangular world XY map')
        return self.u,self.v,self.values


@dataclass(frozen=True)
class CubeData:
    counts:tuple
    origin:tuple
    grid_vectors:tuple
    values:tuple
    atoms:tuple
    comments:tuple
    raw_headers:tuple
    source_units:str
    source_sha256:str
    source_origin:tuple
    source_grid_vectors:tuple
    unit_interpretation:str
    source_name:str|None=None
    scalar_unit:str|None=None
    dataset_ids:tuple=()
    windows:tuple=()
    _inverse_rows:tuple=field(init=False,repr=False)

    def __post_init__(self):
        if len(self.counts)!=3:
            raise ValueError('Grid requires three counts')
        counts=tuple(_integer(n,'grid count',1) for n in self.counts)
        origin=_triple(self.origin,'origin')
        if len(self.grid_vectors)!=3:
            raise ValueError('Grid requires three vectors')
        vectors=tuple(_triple(row,'grid vector') for row in self.grid_vectors)
        values=tuple(_finite(value,'scalar') for value in self.values)
        if len(values)!=counts[0]*counts[1]*counts[2]:
            raise ValueError('Scalar count does not match grid shape')
        object.__setattr__(self,'counts',counts);object.__setattr__(self,'origin',origin)
        object.__setattr__(self,'grid_vectors',vectors);object.__setattr__(self,'values',values)
        object.__setattr__(self,'_inverse_rows',_inverse(vectors))
        for corner in product(*[(0,n-1) for n in counts]):
            world=self.index_to_world(corner)
            recovered=self.world_to_index(world)
            if any(abs(actual-expected)>1e-6 for actual,expected in zip(recovered,corner)):
                raise ValueError('Grid samples are not resolvable at this world-coordinate magnitude')
            for axis,count in enumerate(counts):
                if count==1:
                    continue
                neighbor=list(corner)
                neighbor[axis]+=1 if corner[axis]==0 else -1
                adjacent=self.index_to_world(neighbor)
                if adjacent==world:
                    raise ValueError('Adjacent grid samples collapse at this world-coordinate magnitude')
                recovered=self.world_to_index(adjacent)
                if any(abs(actual-expected)>1e-6 for actual,expected in zip(recovered,neighbor)):
                    raise ValueError('Adjacent grid samples are not resolvable at this world-coordinate magnitude')

    @property
    def metadata(self):
        return {'source_name':self.source_name,'source_sha256':self.source_sha256,
                'source_units':self.source_units,'world_length_unit':'angstrom',
                'unit_interpretation':self.unit_interpretation,'bohr_angstrom':BOHR_ANGSTROM,
                'source_origin':self.source_origin,'source_grid_vectors':self.source_grid_vectors,
                'counts':self.counts,'origin_angstrom':self.origin,'windows':self.windows,
                'comments':self.comments,'raw_headers':self.raw_headers,
                'dataset_ids':self.dataset_ids,
                'atoms':[{'atomic_number':atom.atomic_number,'nuclear_charge':atom.nuclear_charge,
                          'source_position':atom.source_position,'position_angstrom':atom.position}
                         for atom in self.atoms],
                'scalar_unit':self.scalar_unit,'scalar_conversion':'none',
                'data_order':'x-outer/y-middle/z-inner','grid_location':'sample-points',
                'source_scope':'Parsed input, not an independently qualified scientific calculation'}

    def value(self,i,j,k):
        indices=(i,j,k)
        for index,count in zip(indices,self.counts):
            _integer(index,'grid index')
            if index>=count:
                raise ValueError('grid index is outside data bounds')
        return self.values[(i*self.counts[1]+j)*self.counts[2]+k]

    def index_to_world(self,index):
        index=_triple(index,'index')
        return tuple(_finite(origin+_dot(index,tuple(vector[axis] for vector in self.grid_vectors)),
                             'world coordinate') for axis,origin in enumerate(self.origin))

    def world_to_index(self,point):
        point=_triple(point,'world point')
        delta=tuple(_finite(value-origin,'world offset') for value,origin in zip(point,self.origin))
        return tuple(_dot(row,delta) for row in self._inverse_rows)

    def interpolate_world(self,point):
        indices=self.world_to_index(point)
        choices=[]
        for value,count in zip(indices,self.counts):
            tolerance=1e-9*max(1,count-1)
            if value < -tolerance or value > count-1+tolerance:
                raise ValueError('Interpolation point is outside the sampled grid; extrapolation is disabled')
            value=max(0,min(count-1,value))
            if count==1:
                choices.append(((0,1.0),))
            else:
                lower=min(int(floor(value)),count-2)
                fraction=value-lower
                choices.append(((lower,1-fraction),(lower+1,fraction)))
        return _finite(fsum(self.value(i,j,k)*wi*wj*wk
                            for (i,wi),(j,wj),(k,wk) in product(*choices)),'interpolated scalar')

    def window(self, start, counts, *, periodic_axes=()):
        """Select original samples on the same affine basis, with optional wrapping."""
        start, counts, periodic_axes = tuple(start), tuple(counts), tuple(periodic_axes)
        if (len(start) != 3 or len(counts) != 3
                or any(type(n) is not int for n in (*start, *counts))
                or any(type(axis) is not int or not 0 <= axis <= 2 for axis in periodic_axes)
                or len(set(periodic_axes)) != len(periodic_axes)):
            raise ValueError("Supply three integer indices and counts and distinct periodic axes")
        indices = []
        for axis, (first, count, extent) in enumerate(zip(start, counts, self.counts, strict=True)):
            if not 1 <= count <= extent:
                raise ValueError("Window counts must be positive and fit one parent-grid period")
            selection = range(first, first + count)
            if axis in periodic_axes:
                indices.append(tuple(i % extent for i in selection))
            elif 0 <= first and first + count <= extent:
                indices.append(selection)
            else:
                raise ValueError("Window exceeds a nonperiodic grid axis")
        _, ny, nz = self.counts
        values = tuple(self.values[(i * ny + j) * nz + k]
                       for i in indices[0] for j in indices[1] for k in indices[2])
        record = {"start": start, "counts": counts, "periodic_axes": periodic_axes,
                  "parent_counts": self.counts}
        return replace(self, counts=counts, origin=self.index_to_world(start),
                       values=values, windows=(*self.windows, record))

    def axis_slice(self,axis,index):
        if isinstance(axis,str):
            if axis.lower() not in ('x','y','z'):
                raise ValueError('axis must be x/y/z or 0/1/2')
            axis='xyz'.index(axis.lower())
        if isinstance(axis,bool) or not isinstance(axis,int) or not 0<=axis<=2:
            raise ValueError('axis must be x/y/z or 0/1/2')
        _integer(index,'slice index')
        if index>=self.counts[axis]:
            raise ValueError('slice index is outside the sampled grid')
        u_axis,v_axis=tuple(number for number in range(3) if number!=axis)
        u_step=self.grid_vectors[u_axis];v_step=self.grid_vectors[v_axis]
        lu,lv=hypot(*u_step),hypot(*v_step)
        base=[0,0,0];base[axis]=index
        rows=[]
        for v_index in range(self.counts[v_axis]):
            row=[]
            for u_index in range(self.counts[u_axis]):
                position=list(base);position[u_axis]=u_index;position[v_axis]=v_index
                row.append(self.value(*position))
            rows.append(tuple(row))
        return Slice2D(axis,index,self.index_to_world(base),
                       tuple(value/lu for value in u_step),tuple(value/lv for value in v_step),
                       tuple(i*lu for i in range(self.counts[u_axis])),
                       tuple(i*lv for i in range(self.counts[v_axis])),tuple(rows),(u_axis,v_axis),
                       self.source_sha256,self.scalar_unit)


def _parse(raw, *, length_unit,scalar_unit,source_name,max_voxels,max_atoms):
    try:
        text=raw.decode('utf-8-sig')
    except UnicodeDecodeError as error:
        raise ValueError('Cube input must be a UTF-8/ASCII formatted text file') from error
    stream=StringIO(text)
    headers=[]
    def line(label):
        value=stream.readline()
        if not value:
            raise ValueError('Truncated Cube '+label)
        value=value.rstrip('\r\n');headers.append(value)
        return value
    comments=(line('first comment'),line('second comment'))
    loop=re.search(r'OUTER\s+LOOP:\s*([XYZ]).*?MIDDLE\s+LOOP:\s*([XYZ]).*?INNER\s+LOOP:\s*([XYZ])',
                   comments[1],re.IGNORECASE)
    if loop and tuple(label.upper() for label in loop.groups())!=('X','Y','Z'):
        raise ValueError('Alternate Cube loop order is unsupported; expected X/Y/Z')
    fields=line('origin header').split(maxsplit=5)
    if len(fields) not in (4,5):
        raise ValueError('Cube origin header requires NATOMS, origin and optional NVAL')
    signed_atom_count=_int_token(fields[0],'atom count')
    orbital_cube=signed_atom_count<0
    atom_count=abs(signed_atom_count)
    if atom_count>max_atoms:
        raise ValueError('Cube atom count exceeds max_atoms budget')
    source_origin=tuple(_float_token(value,'origin') for value in fields[1:4])
    nval=_int_token(fields[4],'NVAL') if len(fields)==5 else 1
    if nval!=1:
        raise ValueError('Only single-dataset scalar Cube with NVAL=1 is supported')
    signed_counts=[];source_vectors=[]
    for axis in range(3):
        fields=line('grid axis').split(maxsplit=4)
        if len(fields)!=4:
            raise ValueError('Each Cube grid axis requires count and three vector components')
        count=_int_token(fields[0],'axis count')
        if count==0:
            raise ValueError('Cube axis count must be nonzero')
        signed_counts.append(count)
        source_vectors.append(tuple(_float_token(value,'grid vector') for value in fields[1:]))
    if len({count>0 for count in signed_counts})!=1:
        raise ValueError('Mixed axis count signs are unsupported; unit convention must be consistent')
    counts=tuple(abs(count) for count in signed_counts)
    expected=counts[0]*counts[1]*counts[2]
    if expected>max_voxels:
        raise ValueError('Cube sample count exceeds max_voxels budget')
    if length_unit not in (None,'bohr','angstrom'):
        raise ValueError('length_unit must be bohr, angstrom or None')
    if length_unit is None and signed_counts[0]<0:
        raise ValueError('Negative axis-count unit convention is ambiguous; set length_unit explicitly')
    units=length_unit or 'bohr'
    interpretation='explicit length_unit override' if length_unit is not None else 'positive-count Gaussian output convention: bohr'
    factor=BOHR_ANGSTROM if units=='bohr' else 1.0
    converted=lambda xyz:tuple(_finite(value*factor,'converted coordinate') for value in xyz)
    atoms=[]
    for number in range(atom_count):
        fields=line('atom row').split(maxsplit=5)
        if len(fields)!=5:
            raise ValueError('Each Cube atom row requires atomic number, nuclear charge and three coordinates')
        atomic_number=_int_token(fields[0],'atomic number')
        if not 0<=atomic_number<=118:
            raise ValueError('Atomic number is outside supported 0..118 range')
        charge=_float_token(fields[1],'nuclear charge')
        position=tuple(_float_token(value,'atom position') for value in fields[2:])
        atoms.append(CubeAtom(atomic_number,charge,converted(position),position))
    dataset_ids=()
    if orbital_cube:
        fields=line('orbital dataset header').split()
        if not fields:
            raise ValueError('Orbital Cube requires a dataset count and orbital identifier')
        dataset_count=_int_token(fields[0],'orbital dataset count')
        if dataset_count!=1 or len(fields)!=2:
            raise ValueError('Only a single-orbital Cube dataset is supported')
        dataset_id=_int_token(fields[1],'orbital dataset identifier')
        if dataset_id<0:
            raise ValueError('Orbital dataset identifier must be nonnegative')
        dataset_ids=(dataset_id,)
    values=[]
    for row in stream:
        for match in re.finditer(r'\S+',row):
            if len(values)>=expected:
                raise ValueError('Extra Cube data token after expected scalar count')
            values.append(_float_token(match.group(),'scalar'))
    if len(values)!=expected:
        raise ValueError(f'Cube scalar count mismatch: expected {expected}, found {len(values)}')
    if scalar_unit is not None and (not isinstance(scalar_unit,str) or not scalar_unit.strip()):
        raise ValueError('scalar_unit must be a nonempty explicit label or None')
    return CubeData(counts,converted(source_origin),tuple(converted(row) for row in source_vectors),
                    tuple(values),tuple(atoms),comments,tuple(headers),units,hashlib.sha256(raw).hexdigest(),
                    source_origin,tuple(source_vectors),interpretation,source_name,scalar_unit,dataset_ids)


def parse_cube(text, *, length_unit=None,scalar_unit=None,source_name=None,
               max_voxels=2000000,max_atoms=100000,max_bytes=64000000):
    """Parse one bounded formatted scalar Cube; data order is x/y/z nested."""
    _integer(max_voxels,'max_voxels',1);_integer(max_atoms,'max_atoms')
    _integer(max_bytes,'max_bytes',1)
    if not isinstance(text,str):
        raise ValueError('parse_cube expects text; use read_cube for a source file')
    if len(text)>max_bytes:
        raise ValueError('Cube source exceeds max_bytes budget')
    raw=text.encode('utf-8')
    if len(raw)>max_bytes:
        raise ValueError('Cube source exceeds max_bytes budget')
    return _parse(raw,length_unit=length_unit,scalar_unit=scalar_unit,source_name=source_name,
                  max_voxels=max_voxels,max_atoms=max_atoms)


def read_cube(path, *, length_unit=None,scalar_unit=None,max_voxels=2000000,
              max_atoms=100000,max_bytes=64000000):
    """Read at most max_bytes+1 source bytes; preserve their exact SHA-256."""
    _integer(max_voxels,'max_voxels',1);_integer(max_atoms,'max_atoms')
    _integer(max_bytes,'max_bytes',1)
    path=Path(path).expanduser()
    with path.open('rb') as handle:
        raw=handle.read(max_bytes+1)
    if len(raw)>max_bytes:
        raise ValueError('Cube source exceeds max_bytes budget')
    return _parse(raw,length_unit=length_unit,scalar_unit=scalar_unit,source_name=str(path),
                  max_voxels=max_voxels,max_atoms=max_atoms)
