# SPDX-License-Identifier: MIT
"""Caller-defined lattice geometry to editable native PowerPoint primitives.

No CIF parsing, symmetry, chemistry, bonding or crystallographic inference.
Direct vectors are world-space columns; f maps to origin + a*f0+b*f1+c*f2.
Miller sections mean h*f0+k*f1+l*f2=offset, without reducing hkl.
"""
from dataclasses import asdict, dataclass, fields, is_dataclass, replace
from itertools import islice, product
from math import atan2, floor, hypot, isfinite, pi
from numbers import Real
import re

from spatial_geometry import Camera


class CrystalError(ValueError):
    pass


class CrystalBudgetError(CrystalError):
    pass


def _number(value, label, bound=1e7):
    if isinstance(value, bool) or not isinstance(value, Real) or not isfinite(value) or abs(value)>bound:
        raise CrystalError(label+' must be a finite bounded number, not bool')
    return float(value)


def _items(values, cap, label):
    try:
        result=tuple(islice(iter(values), cap+1))
    except TypeError as error:
        raise CrystalError(label+' must be a finite sequence') from error
    if len(result)>cap:
        raise CrystalBudgetError(label+' exceeds finite sequence limit')
    return result


def _vector(values, label, bound=1e7):
    result=_items(values, 3, label)
    if len(result)!=3:
        raise CrystalError(label+' must contain three coordinates')
    return tuple(_number(v, label, bound) for v in result)


def _integers(values, label, bound=1000):
    result=_items(values, 3, label)
    if len(result)!=3 or any(type(v) is not int or abs(v)>bound for v in result):
        raise CrystalError(label+' must contain three bounded integers, not bool')
    return result


def _text(value, label):
    if not isinstance(value, str) or not 1<=len(value)<=96 or any(ord(c)<32 for c in value):
        raise CrystalError(label+' must be nonempty text of at most 96 characters')
    return value


def _color(value):
    if not isinstance(value, str) or not re.fullmatch('[0-9A-Fa-f]{6}', value):
        raise CrystalError('color must be an explicit six-digit RGB')
    return value.upper()


def _pair(values, label, bound):
    result=_items(values,2,label)
    if len(result)!=2:raise CrystalError(label+' needs two values')
    return tuple(_number(v,label,bound) for v in result)


def _dot(a, b):
    return sum(x*y for x,y in zip(a,b))


def _cross(a, b):
    return (a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0])


def _sub(a, b):
    return tuple(x-y for x,y in zip(a,b))


def _twice_area(points):
    local=tuple(_sub(p,points[0]) for p in points)
    return sum(a[0]*b[1]-a[1]*b[0] for a,b in zip(local,local[1:]+local[:1]))


@dataclass(frozen=True)
class Lattice:
    a: tuple
    b: tuple
    c: tuple
    unit: str
    origin: tuple=(0,0,0)

    def __post_init__(self):
        for key in ('a','b','c','origin'):
            object.__setattr__(self,key,_vector(getattr(self,key),key))
        _text(self.unit,'lattice unit')
        lengths=tuple(hypot(*v) for v in (self.a,self.b,self.c))
        if min(lengths)<1e-6 or max(lengths)>1e6:
            raise CrystalError('direct vectors must have lengths in [1e-6, 1e6]')
        if abs(self.signed_volume)/(lengths[0]*lengths[1]*lengths[2])<=1e-9:
            raise CrystalError('degenerate or ill-conditioned lattice')

    @property
    def signed_volume(self):
        return _dot(self.a,_cross(self.b,self.c))

    def reciprocal(self, *, two_pi):
        """Return rows of the inverse lattice, optionally multiplied by 2*pi."""
        if type(two_pi) is not bool:
            raise CrystalError('two_pi must be an explicit bool')
        factor=(2*pi if two_pi else 1)/self.signed_volume
        return tuple(tuple(factor*x for x in v) for v in
                     (_cross(self.b,self.c),_cross(self.c,self.a),_cross(self.a,self.b)))

    def world(self, fractional):
        f=_vector(fractional,'fractional coordinate')
        result=tuple(self.origin[k]+sum(f[i]*v[k] for i,v in enumerate((self.a,self.b,self.c))) for k in range(3))
        if any(not isfinite(v) or abs(v)>1e12 for v in result):
            raise CrystalError('world coordinate exceeds finite domain')
        return result

    def fractional(self, world):
        value=_sub(_vector(world,'world coordinate',1e12),self.origin)
        return tuple(_dot(row,value) for row in self.reciprocal(two_pi=False))


@dataclass(frozen=True)
class Supercell:
    counts: tuple
    start: tuple=(0,0,0)

    def __post_init__(self):
        object.__setattr__(self,'counts',_integers(self.counts,'supercell counts',16))
        object.__setattr__(self,'start',_integers(self.start,'supercell start'))
        if min(self.counts)<1 or self.cell_count>512:
            raise CrystalBudgetError('supercell requires positive counts and at most 512 cells')

    @property
    def cell_count(self):
        return self.counts[0]*self.counts[1]*self.counts[2]

    @property
    def end(self):
        return tuple(s+n for s,n in zip(self.start,self.counts))


@dataclass(frozen=True)
class BasisSite:
    label: str
    element: str
    fractional: tuple
    color: str
    label_offset: tuple | None=None

    def __post_init__(self):
        _text(self.label,'basis label');_text(self.element,'caller element')
        object.__setattr__(self,'fractional',_vector(self.fractional,'basis fractional coordinate'))
        object.__setattr__(self,'color',_color(self.color))
        if self.label_offset is not None:object.__setattr__(self,'label_offset',_pair(self.label_offset,'site label offset',100))
        if any(not 0<=v<1 for v in self.fractional):
            raise CrystalError('basis coordinates must be in [0,1); no implicit wrapping')


@dataclass(frozen=True)
class MillerPlane:
    hkl: tuple
    offset: float
    label: str
    color: str='D79B42'
    opacity: float=28

    def __post_init__(self):
        object.__setattr__(self,'hkl',_integers(self.hkl,'hkl'))
        if self.hkl==(0,0,0):raise CrystalError('hkl must be nonzero')
        object.__setattr__(self,'offset',_number(self.offset,'plane offset',1e6))
        _text(self.label,'plane label');object.__setattr__(self,'color',_color(self.color))
        object.__setattr__(self,'opacity',_number(self.opacity,'plane opacity',100))
        if not 0<self.opacity<=100:raise CrystalError('plane opacity must be in (0,100]')


@dataclass(frozen=True)
class MillerSlice:
    hkl: tuple
    lower: float
    upper: float
    label: str
    color: str='29989D'

    def __post_init__(self):
        p=MillerPlane(self.hkl,self.lower,self.label,self.color)
        object.__setattr__(self,'hkl',p.hkl);object.__setattr__(self,'lower',p.offset)
        object.__setattr__(self,'color',p.color)
        object.__setattr__(self,'upper',_number(self.upper,'slice upper',1e6))
        if self.upper<=self.lower:raise CrystalError('slice lower must be less than upper')


@dataclass(frozen=True)
class DefectMarker:
    fractional: tuple
    label: str
    kind: str
    color: str='B24D64'

    def __post_init__(self):
        object.__setattr__(self,'fractional',_vector(self.fractional,'marker fractional coordinate'))
        _text(self.label,'marker label');object.__setattr__(self,'color',_color(self.color))
        if self.kind not in ('vacancy','substitution','interstitial','note'):
            raise CrystalError('marker kind must be caller-declared vacancy/substitution/interstitial/note')


@dataclass(frozen=True)
class CrystalStyle:
    atom_radius_px: float=5
    label_size_pt: float=9
    edge_width_pt: float=.9
    edge_color: str='718594'
    text_color: str='293F50'
    label_offset: tuple=(7,-14)
    annotation_origin: tuple | None=None

    def __post_init__(self):
        for key,low,high in (('atom_radius_px',.1,40),('label_size_pt',4,32),('edge_width_pt',.1,8)):
            v=_number(getattr(self,key),key,high)
            if v<low:raise CrystalError(key+' is below finite minimum')
            object.__setattr__(self,key,v)
        for key in ('edge_color','text_color'):object.__setattr__(self,key,_color(getattr(self,key)))
        object.__setattr__(self,'label_offset',_pair(self.label_offset,'label offset',100))
        if self.annotation_origin is not None:
            object.__setattr__(self,'annotation_origin',_pair(self.annotation_origin,'annotation origin',1e7))


@dataclass(frozen=True)
class CrystalBudget:
    max_cells: int=512
    max_atoms: int=1024
    max_edges: int=4096
    max_planes: int=16
    max_markers: int=64
    max_shapes: int=8192
    max_commands: int=16384

    def __post_init__(self):
        caps=(512,1024,4096,16,64,8192,16384)
        for (key,value),cap in zip(asdict(self).items(),caps):
            if type(value) is not int or not 1<=value<=cap:
                raise CrystalBudgetError(key+' must be a positive integer no greater than '+str(cap))


@dataclass(frozen=True)
class AtomPoint:
    basis_index: int
    cell: tuple
    fractional: tuple
    world: tuple
    screen: tuple
    label: str
    element: str
    color: str
    slices: tuple


@dataclass(frozen=True)
class SectionPolygon:
    plane: MillerPlane
    fractional: tuple
    world: tuple
    screen: tuple
    normal: tuple
    reciprocal_two_pi: bool
    boundary_role: str=''


@dataclass(frozen=True)
class Primitive:
    role: str
    key: str
    commands: tuple=()
    box: tuple=()
    text: str=''
    color: str='293F50'
    opacity: float=100
    stroke: str=''
    width: float=1


@dataclass(frozen=True)
class PreparedCrystal:
    lattice: Lattice
    basis: tuple
    supercell: Supercell
    camera: Camera
    reciprocal_two_pi: bool
    planes: tuple
    slices: tuple
    markers: tuple
    style: CrystalStyle
    budget: CrystalBudget
    atoms: tuple
    sections: tuple
    primitives: tuple
    collapsed_edges: tuple

    @property
    def shape_count(self):return 1+len(self.primitives)

    @property
    def path_commands(self):return sum(len(p.commands) for p in self.primitives)


@dataclass(frozen=True)
class _SourceSliceCrystal(PreparedCrystal):
    # Original parsed fractions before periodic wrapping (only for membership).
    # Keeping them in this exact variant preserves legacy non-slice plan hashes.
    source_fractions: tuple


def _canonical(value, cls, label):
    if type(value) is not cls:raise CrystalError(label+' requires exact '+cls.__name__)
    return cls(**asdict(value))


def _same(actual, expected):
    """Typed replay equality: bool must not impersonate 1 or 0 in a plan."""
    if type(actual) is not type(expected):return False
    if is_dataclass(expected):return all(_same(getattr(actual,f.name),getattr(expected,f.name)) for f in fields(expected))
    if type(expected) is tuple:
        return len(actual)==len(expected) and all(_same(a,b) for a,b in zip(actual,expected))
    return actual==expected


def _camera(value):
    value=_canonical(value,Camera,'camera')
    if value.projection!='orthographic':raise CrystalError('only explicit orthographic Camera is supported')
    for key in ('scale','azimuth','elevation','focal_distance','near'):_number(getattr(value,key),'camera '+key)
    if value.scale<1e-6:raise CrystalError('camera scale is too small')
    for v in value.origin:_number(v,'camera origin')
    return value


def _project(camera, point):
    result=camera.project(point)
    if any(not isfinite(v) or abs(v)>1e7 for v in result):raise CrystalError('projected coordinate exceeds finite domain')
    return result


def _box_edges(cell):
    start,end=cell.start,cell.end
    for axis in range(3):
        other=[i for i in range(3) if i!=axis]
        for choices in product((0,1),repeat=2):
            a=list(start);b=list(start);b[axis]=end[axis]
            for i,c in zip(other,choices):a[i]=b[i]=(end if c else start)[i]
            yield tuple(a),tuple(b)


def plane_section(lattice, supercell, plane, camera, *, reciprocal_two_pi):
    """Intersect the closed fractional supercell box with h.f=offset.

    A missing/point/edge intersection, edge-on projection or native-collapsed
    polygon is rejected. Exact coplanar box faces are accepted. No facet is
    silently invented for an out-of-box Miller offset.
    """
    lattice=_canonical(lattice,Lattice,'lattice');supercell=_canonical(supercell,Supercell,'supercell')
    plane=_canonical(plane,MillerPlane,'plane');camera=_camera(camera)
    if type(reciprocal_two_pi) is not bool:raise CrystalError('reciprocal_two_pi must be explicit bool')
    points=[]
    # Classification epsilon scales with the evaluated fractional equation.
    epsilon=1e-12*max(1,abs(plane.offset),sum(abs(h)*max(abs(a),abs(b)) for h,a,b in zip(plane.hkl,supercell.start,supercell.end)))
    def add(point):
        if not any(hypot(*_sub(point,p))<1e-10 for p in points):points.append(point)
    for a,b in _box_edges(supercell):
        da=_dot(plane.hkl,a)-plane.offset;db=_dot(plane.hkl,b)-plane.offset
        if abs(da)<=epsilon:add(tuple(float(v) for v in a))
        if abs(db)<=epsilon:add(tuple(float(v) for v in b))
        if da*db<0 and abs(da)>epsilon and abs(db)>epsilon:
            t=da/(da-db);add(tuple(x+t*(y-x) for x,y in zip(a,b)))
    if len(points)<3:raise CrystalError('plane has no finite-area intersection with supercell')
    normal=tuple(sum(h*r[k] for h,r in zip(plane.hkl,lattice.reciprocal(two_pi=reciprocal_two_pi))) for k in range(3))
    world=tuple(lattice.world(p) for p in points);center=tuple(sum(p[k] for p in world)/len(world) for k in range(3))
    u=_sub(world[0],center);u=tuple(v/hypot(*u) for v in u)
    n=tuple(v/hypot(*normal) for v in normal);v=_cross(n,u)
    order=sorted(range(len(points)),key=lambda i:atan2(_dot(_sub(world[i],center),v),_dot(_sub(world[i],center),u)))
    points=tuple(points[i] for i in order);world=tuple(world[i] for i in order)
    screen=tuple(_project(camera,p) for p in world)
    area=abs(_twice_area(screen))/2
    if area<.01:raise CrystalError('Miller section projection is edge-on or below native area domain')
    native=_native_points(tuple(p[:2] for p in screen))
    turns=[]
    for i in range(len(native)):
        a,b,c=native[i-1],native[i],native[(i+1)%len(native)]
        turns.append((b[0]-a[0])*(c[1]-b[1])-(b[1]-a[1])*(c[0]-b[0]))
    if len(set(native))!=len(native) or abs(_twice_area(native))/2<.005 or not (all(v>0 for v in turns) or all(v<0 for v in turns)):
        raise CrystalError('Miller section collapses on native grid')
    return SectionPolygon(plane,points,world,screen,normal,reciprocal_two_pi)


def _native_points(points):
    """Predict Canvas's 1000-grid path followed by EMU viewport mapping."""
    x=min(p[0] for p in points);y=min(p[1] for p in points)
    w=max(max(p[0] for p in points)-x,.1);h=max(max(p[1] for p in points)-y,.1)
    return tuple((round(x*10160)/10160+round((a-x)*1000)/round(w*1000)*round(w*10160)/10160,
                  round(y*10160)/10160+round((b-y)*1000)/round(h*1000)*round(h*10160)/10160) for a,b in points)


def prepare_crystal(lattice, basis, supercell, camera, *, reciprocal_two_pi,
                    planes=(), slices=(), markers=(), style=CrystalStyle(), budget=CrystalBudget(), source_fractions=None):
    """Prepare finite unit-grid edges, exact basis replicas and declared marks.

    Atoms replicate in the half-open integer cell range, with no periodic end
    copies. A slice highlights membership and draws its two boundary sections;
    it never deletes atoms or changes their fractional positions. Defects are
    explicit overlay symbols, not an inference or an automatic site removal.
    """
    lattice=_canonical(lattice,Lattice,'lattice');supercell=_canonical(supercell,Supercell,'supercell')
    camera=_camera(camera);style=_canonical(style,CrystalStyle,'style');budget=_canonical(budget,CrystalBudget,'budget')
    if type(reciprocal_two_pi) is not bool:raise CrystalError('reciprocal_two_pi must be explicit bool')
    basis=tuple(_canonical(b,BasisSite,'basis site') for b in _items(basis,64,'basis'))
    planes=tuple(_canonical(p,MillerPlane,'plane') for p in _items(planes,budget.max_planes,'planes'))
    slices=tuple(_canonical(s,MillerSlice,'slice') for s in _items(slices,budget.max_planes//2,'slices'))
    markers=tuple(_canonical(m,DefectMarker,'marker') for m in _items(markers,budget.max_markers,'markers'))
    if not basis:raise CrystalError('explicit nonempty basis is required')
    if len({b.label for b in basis})!=len(basis):raise CrystalError('basis labels must be unique')
    if len({b.fractional for b in basis})!=len(basis):raise CrystalError('duplicate basis coordinates require a separate occupancy protocol')
    if supercell.cell_count>budget.max_cells or supercell.cell_count*len(basis)>budget.max_atoms:
        raise CrystalBudgetError('supercell cell/atom budget exceeded')
    if len(planes)+2*len(slices)>budget.max_planes:raise CrystalBudgetError('combined plane budget exceeded')
    if len({p.label for p in planes})!=len(planes) or len({s.label for s in slices})!=len(slices):
        raise CrystalError('plane/slice labels must be unique within each category')
    sections=[]
    for p in planes:sections.append(plane_section(lattice,supercell,p,camera,reciprocal_two_pi=reciprocal_two_pi))
    for s in slices:
        for level,suffix in ((s.lower,'lower'),(s.upper,'upper')):
            section=plane_section(lattice,supercell,MillerPlane(s.hkl,level,s.label,s.color,14),camera,reciprocal_two_pi=reciprocal_two_pi)
            sections.append(replace(section,boundary_role=suffix))
    primitives=[];command_count=0
    def push(p):
        nonlocal command_count
        primitives.append(p)
        command_count+=len(p.commands)
        if len(primitives)+1>budget.max_shapes or command_count>budget.max_commands:
            raise CrystalBudgetError('native shape/path command budget exceeded')
    # Transparent plane overlays precede grid/point glyphs. This is an explicit
    # x-ray diagram layer order, not a 3-D visibility or translucent CSG solver.
    for i,section in enumerate(sections):
        p=section.plane;xy=tuple(v[:2] for v in section.screen)
        commands=(('M',*xy[0]),*(('L',*v) for v in xy[1:]),('Z',))
        push(Primitive('miller_section',str(i),commands,color=p.color,opacity=p.opacity,stroke=p.color,width=.8))
        center=tuple(sum(p[k] for p in xy)/len(xy) for k in range(2))
        display_label=p.label+(' '+section.boundary_role if section.boundary_role else '')
        number=f'{p.offset:g}'
        if float(number)!=p.offset:number=str(p.offset)
        text=f'{display_label}: {p.hkl} . f = {number}'
        tx,ty=style.annotation_origin if style.annotation_origin is not None else (center[0]+8,center[1]+8)
        if style.annotation_origin is not None:ty+=24*i
        push(Primitive('plane_label',str(i),box=(tx,ty,min(360,8*len(text)),22),text=text,color=p.color))
    collapsed=[];edge_count=0
    for axis in range(3):
        ranges=[range(s,e+(0 if k==axis else 1)) for k,(s,e) in enumerate(zip(supercell.start,supercell.end))]
        for a in product(*ranges):
            edge_count+=1
            if edge_count>budget.max_edges:raise CrystalBudgetError('unit edge budget exceeded')
            b=tuple(v+(i==axis) for i,v in enumerate(a));xy=tuple(_project(camera,lattice.world(p))[:2] for p in (a,b))
            key=f'{axis}:{a}'
            if hypot(*_sub(*xy))<.002 or len(set(_native_points(xy)))!=2:
                collapsed.append(key);continue
            push(Primitive('cell_edge',key,(('M',*xy[0]),('L',*xy[1])),stroke=style.edge_color,width=style.edge_width_pt))
        midpoint=tuple(v+(.5 if i==axis else 0) for i,v in enumerate(supercell.start))
        x,y,_=_project(camera,lattice.world(midpoint))
        push(Primitive('basis_axis_label',str(axis),box=(x+4,y+4,26,22),text=('a','b','c')[axis],color=style.text_color))
    # Compare source decimal levels inclusively, without an arbitrary epsilon.
    # In particular .1 + .2 and .3 have the same source level, while a site
    # explicitly just outside the boundary remains outside. The unwrapped
    # sources must reproduce the actual basis; they never enter projection.
    levels=[];limits=[]
    if source_fractions is not None:
        source_fractions=tuple(_vector(v,'source fraction') for v in _items(source_fractions,64,'source fractions'))
        if not slices or len(source_fractions)!=len(basis) or any(tuple(x-floor(x) for x in raw)!=b.fractional for raw,b in zip(source_fractions,basis)):
            raise CrystalError('Slice source fractions must reproduce the exact periodic representatives')
    if slices:
        from fractions import Fraction
        limits=[(Fraction(str(s.lower)),Fraction(str(s.upper))) for s in slices]
        for raw in (source_fractions or tuple(b.fractional for b in basis)):
            f0=tuple(Fraction(str(x))-floor(x) for x in raw)
            levels.append(tuple(_dot(s.hkl,f0) for s in slices))
    atoms=[]
    for cell in product(*(range(s,e) for s,e in zip(supercell.start,supercell.end))):
        for index,b in enumerate(basis):
            f=tuple(x+y for x,y in zip(cell,b.fractional));world=lattice.world(f);screen=_project(camera,world)
            membership=tuple(i for i,s in enumerate(slices) if limits[i][0]<=levels[index][i]+_dot(s.hkl,cell)<=limits[i][1])
            atoms.append(AtomPoint(index,cell,f,world,screen,b.label,b.element,b.color,membership))
    atoms.sort(key=lambda a:a.screen[2])
    for i,atom in enumerate(atoms):
        x,y=atom.screen[:2];r=style.atom_radius_px
        push(Primitive('atom_point',str(i),box=(x-r,y-r,2*r,2*r),color=atom.color,stroke=style.text_color,width=.5))
        if atom.slices:push(Primitive('slice_atom_mark',str(i),box=(x-r-2,y-r-2,2*r+4,2*r+4),stroke=slices[atom.slices[0]].color,width=1.3))
        text=f'{atom.element}:{atom.label} [{",".join(map(str,atom.cell))}]'
        dx,dy=basis[atom.basis_index].label_offset or style.label_offset
        push(Primitive('atom_label',str(i),box=(x+dx,y+dy,min(360,8*len(text)),21),text=text,color=style.text_color))
    for i,m in enumerate(markers):
        if any(not a<=v<=b for a,v,b in zip(supercell.start,m.fractional,supercell.end)):
            raise CrystalError('marker is outside the closed supercell domain')
        x,y,_=_project(camera,lattice.world(m.fractional));r=style.atom_radius_px+5
        push(Primitive('defect_mark',str(i),box=(x-r,y-r,2*r,2*r),stroke=m.color,width=1.5))
        push(Primitive('defect_cross',str(i),(('M',x-r*.7,y-r*.7),('L',x+r*.7,y+r*.7),('M',x-r*.7,y+r*.7),('L',x+r*.7,y-r*.7)),stroke=m.color,width=1))
        tx,ty=style.annotation_origin if style.annotation_origin is not None else (x+r+4,y+8)
        if style.annotation_origin is not None:ty+=24*(len(sections)+i)
        push(Primitive('defect_label',str(i),box=(tx,ty,min(360,8*(len(m.label)+len(m.kind)+2)),22),text=m.kind+': '+m.label,color=m.color))
    args=(lattice,basis,supercell,camera,reciprocal_two_pi,planes,slices,markers,style,budget,tuple(atoms),tuple(sections),tuple(primitives),tuple(collapsed))
    return PreparedCrystal(*args) if source_fractions is None else _SourceSliceCrystal(*args,source_fractions)


def is_prepared_crystal(value):
    return type(value) in (PreparedCrystal,_SourceSliceCrystal)


def reprepare_crystal(c):
    if not is_prepared_crystal(c):raise CrystalError('expected exact PreparedCrystal')
    return prepare_crystal(c.lattice,c.basis,c.supercell,c.camera,reciprocal_two_pi=c.reciprocal_two_pi,
        planes=c.planes,slices=c.slices,markers=c.markers,style=c.style,budget=c.budget,
        source_fractions=getattr(c,"source_fractions",None))


def emit_crystal(canvas, name, prepared, *, literal_site_labels=False):
    """Replay finite preparation, then emit one native group transactionally."""
    _text(name,'crystal group name')
    if type(literal_site_labels) is not bool:raise CrystalError('literal_site_labels requires an explicit boolean')
    if not is_prepared_crystal(prepared):raise CrystalError('expected exact PreparedCrystal')
    budget=_canonical(prepared.budget,CrystalBudget,'prepared budget')
    if type(prepared.primitives) is not tuple or len(prepared.primitives)+1>budget.max_shapes:
        raise CrystalBudgetError('prepared shapes exceed finite budget')
    commands=0
    for p in prepared.primitives:
        if type(p) is not Primitive or type(p.commands) is not tuple:raise CrystalError('invalid immutable primitive payload')
        commands+=len(p.commands)
        if commands>budget.max_commands:raise CrystalBudgetError('prepared commands exceed finite budget')
    for values,limit in ((prepared.atoms,budget.max_atoms),(prepared.sections,budget.max_planes),(prepared.collapsed_edges,budget.max_edges)):
        if type(values) is not tuple or len(values)>limit:raise CrystalBudgetError('prepared evidence exceeds finite domain')
    expected=reprepare_crystal(prepared)
    if not _same(prepared,expected):raise CrystalError('prepared crystal differs from deterministic preparation replay')
    from edit_native import set_semantic_metadata
    tree=canvas.slide.shapes._spTree;old=tuple(tree)
    try:
        shapes=[]
        for p in prepared.primitives:
            label=f'{name} / {p.role} {p.key}'
            if p.commands:
                shape=canvas.path(label,p.commands,(p.color,p.opacity) if p.role=='miller_section' else None,p.stroke or None,p.width)
            elif p.text:
                shape=canvas.text(label,p.text,*p.box,prepared.style.label_size_pt,hex_color=p.color,
                                  literal_text=literal_site_labels and p.role=='atom_label')
            else:
                fill=p.color if p.role=='atom_point' else None
                shape=canvas.ellipse(label,*p.box,fill,p.stroke or None,p.width)
            metadata={'role':p.role,'crystal_key':p.key}
            if p.role in ('atom_point','atom_label','slice_atom_mark'):
                atom=prepared.atoms[int(p.key)]
                metadata.update({'basis_index':atom.basis_index,'cell':atom.cell,'fractional':atom.fractional,
                                 'element':atom.element,'site_label':atom.label,'slice_membership':atom.slices})
            elif p.role in ('miller_section','plane_label'):
                section=prepared.sections[int(p.key)]
                metadata.update({'hkl':section.plane.hkl,'offset':section.plane.offset,'world_normal':section.normal,
                                 'reciprocal_two_pi':prepared.reciprocal_two_pi})
                if section.boundary_role:metadata.update(boundary_role=section.boundary_role,slice_label=section.plane.label)
            elif p.role.startswith('defect_'):
                marker=prepared.markers[int(p.key)]
                metadata.update({'fractional':marker.fractional,'kind':marker.kind,'label':marker.label,
                                 'interpretation':'caller-declared symbol; no site removal'})
            set_semantic_metadata(shape,metadata)
            shapes.append(shape)
        group=canvas.group(name,shapes)
        set_semantic_metadata(group,{'role':'caller_defined_crystal','protocol':'crystal_geometry_v1',
            'shape_count':prepared.shape_count,'path_commands':prepared.path_commands,
            'signed_volume':prepared.lattice.signed_volume,'unit':prepared.lattice.unit,
            'direct_vectors':(prepared.lattice.a,prepared.lattice.b,prepared.lattice.c),'origin':prepared.lattice.origin,
            'reciprocal_two_pi':prepared.reciprocal_two_pi,
            'miller_equation':'h dot fractional = offset','display':'xray_orthographic_point_glyphs'})
        return group
    except Exception:
        for element in list(tree):
            if element not in old:tree.remove(element)
        # Canvas grouping only moves task-created leaves. Reinsert old elements
        # in original order defensively if an injected group failure moved them.
        for index,element in enumerate(old):
            if element.getparent() is not tree or tree.index(element)!=index:tree.insert(index,element)
        raise


def draw_crystal(canvas,name,lattice,basis,supercell,camera,**options):
    return emit_crystal(canvas,name,prepare_crystal(lattice,basis,supercell,camera,**options))
