# SPDX-License-Identifier: MIT
"""Explicit periodic images -> finite selection -> opaque native spheres/rods.

The lattice/Miller context is an explicitly separate X-ray layer behind opaque
solids. This adapter neither guesses chemistry nor resolves disordered sites.
"""
from dataclasses import asdict, dataclass
from hashlib import sha256
import json

from periodic_structure import (FinitePeriodicSelection, finite_structure,
    canonical, crystal_input, text)
from periodic_symmetry import ExpandedPeriodic, nominal_fraction
from structure_data import parse_xyz
from ball_stick_scene import AtomDisplay, BallStickCamera
from cylinder_bonds import (CylinderBondOptions, CylinderBondBudget,
    prepare_cylinder_bonds, emit_cylinder_bonds)
from crystal_geometry import (Supercell, CrystalStyle, CrystalBudget,
    prepare_crystal)
from spatial_geometry import Camera


def _cell(v):
    if type(v) not in (tuple,list) or len(v)!=3 or any(type(x) is not int or abs(x)>100 for x in v):
        raise ValueError('bounded integer image triple required')
    return tuple(v)


@dataclass(frozen=True)
class PeriodicBond:
    identity: str
    a: str
    b: str
    image_shift: tuple
    order: int
    source: str

    def __post_init__(self):
        for k in ('identity','a','b','source'):
            text(getattr(self,k),k,256)
            if not getattr(self,k).strip(): raise ValueError('explicit nonempty bond '+k+' required')
        object.__setattr__(self,'image_shift',_cell(self.image_shift))
        if type(self.order) is not int or self.order not in (1,2,3): raise ValueError('explicit bond order 1..3 required')
        if self.a==self.b and self.image_shift==(0,0,0): raise ValueError('zero-image self bond refused')


@dataclass(frozen=True)
class PeriodicSelection:
    finite: FinitePeriodicSelection
    requested_cells: tuple
    boundary_policy: str
    source_bonds: tuple
    bond_mapping: tuple   # native finite bond index, endpoints, source aliases
    extra_endpoints: tuple


def select_periodic(expanded,cells,*,bonds,boundary_policy,max_atoms=128):
    """Replicate canonical periodic edges once per anchor cell.

    include_endpoints adds only explicitly referenced image sites, not every
    atom in their cells. require_inside rejects any such image. No rod clipping.
    Reverse declarations canonicalize BEFORE replication, retaining all source
    identities and provenance in one physical-edge alias list.
    """
    if type(expanded) is not ExpandedPeriodic: raise ValueError('ExpandedPeriodic required')
    expanded.validate();p=expanded.periodic
    if boundary_policy not in ('include_endpoints','require_inside'): raise ValueError('explicit periodic boundary policy required')
    if type(max_atoms) is not int or not 1<=max_atoms<=128: raise ValueError('atom cap only lowerable from 128')
    if type(cells) not in (list,tuple) or not 1<=len(cells)<=128: raise ValueError('bounded nonempty cells required')
    cells=tuple(_cell(c) for c in cells)
    if len(set(cells))!=len(cells): raise ValueError('duplicate selected cell')
    if type(bonds) not in (list,tuple) or len(bonds)>256 or any(type(b) is not PeriodicBond for b in bonds):
        raise ValueError('bounded explicit PeriodicBond table required (may be empty)')
    bonds=tuple(PeriodicBond(**asdict(b)) for b in bonds)
    if len({b.identity for b in bonds})!=len(bonds): raise ValueError('unique caller bond identities required')
    identities={s.identity for s in p.sites};rank={s.identity:i for i,s in enumerate(p.sites)};templates={}
    for b in bonds:
        if b.a not in identities or b.b not in identities: raise ValueError('unknown expanded site identity')
        forward=(b.a,b.b,b.image_shift);reverse=(b.b,b.a,tuple(-v for v in b.image_shift))
        key=forward if (rank[b.a],rank[b.b],b.image_shift)<=(rank[b.b],rank[b.a],reverse[2]) else reverse
        if key in templates and templates[key][0]!=b.order: raise ValueError('duplicate periodic bond has conflicting order')
        templates.setdefault(key,(b.order,[]))[1].append(b)
    refs=[(s.identity,c) for c in cells for s in p.sites];initial=set(refs);edges={}
    for (a,b,shift),(order,aliases) in sorted(templates.items()):
        for cell in cells:
            target=tuple(x+y for x,y in zip(cell,shift));_cell(target)
            endpoints=((a,cell),(b,target));key=tuple(sorted(endpoints))
            if boundary_policy=='require_inside' and any(r not in initial for r in endpoints):
                raise ValueError('periodic bond endpoint outside selected cells')
            for r in endpoints:
                if r not in refs: refs.append(r)
            if key in edges and edges[key][0]!=order: raise ValueError('finite image edge order conflict')
            edges.setdefault(key,(order,[]))[1].extend(aliases)
    if len(refs)>max_atoms: raise ValueError('finite endpoint atom budget')
    # Use the established finite_structure adapter as a coordinate authority;
    # filter its explicit cell superset without changing any scientific point.
    all_cells=tuple(dict.fromkeys(c for _,c in refs))
    parent=finite_structure(p,all_cells,bonds=[],bond_source='Explicit periodic image selection; no inferred bonds',max_atoms=20000)
    by_ref={(identity,cell):parent.structure.atoms[i-1] for i,identity,cell in parent.source_mapping}
    lookup={r:i for i,r in enumerate(refs,1)};table=[];mapping=[]
    for i,(endpoints,(order,aliases)) in enumerate(sorted(edges.items()),1):
        table.append({'a':lookup[endpoints[0]],'b':lookup[endpoints[1]],'order':order})
        mapping.append((i,endpoints,tuple(sorted({a.identity:a for a in aliases}.values(),key=lambda b:b.identity))))
    lines=[str(len(refs)),'Explicit periodic endpoint images; source '+p.source_sha256]
    for r in refs:
        a=by_ref[r];lines.append(a.element+' '+' '.join(format(v,'.17g') for v in a.position))
    model=parse_xyz('\n'.join(lines)+'\n',bonds={'schema':'structure-bonds-v1','index_base':1,'bonds':table},
        length_unit='angstrom',provenance=('Original periodic SHA256 '+p.source_sha256,
        'Explicit caller-selected connection table; order is a drawing strand count, not inferred chemistry',boundary_policy))
    finite=FinitePeriodicSelection(p,model,tuple((i,*r) for i,r in enumerate(refs,1)),canonical([asdict(b) for b in bonds]))
    return PeriodicSelection(finite,cells,boundary_policy,bonds,tuple(mapping),tuple(r for r in refs if r not in initial))


@dataclass(frozen=True)
class PeriodicSolidPlan:
    expanded: ExpandedPeriodic
    selection: PeriodicSelection
    camera: Camera
    displays: tuple               # (element, world illustrative radius, RGB, material)
    supercell: Supercell
    planes: tuple
    style: CrystalStyle
    options: CylinderBondOptions
    cylinder_budget: CylinderBondBudget
    crystal_budget: CrystalBudget
    cylinders: object
    crystal: object
    context: tuple
    cost: tuple

    @property
    def sha256(self): return sha256(canonical(asdict(self)).encode()).hexdigest()

    def record(self): return json.loads(canonical(asdict(self)))


def prepare_periodic_solid(expanded,cells,camera,displays,*,bonds,boundary_policy,
        supercell=Supercell((1,1,1)),planes=(),style=CrystalStyle(),options=CylinderBondOptions(),
        cylinder_budget=CylinderBondBudget(),crystal_budget=CrystalBudget()):
    if type(expanded) is not ExpandedPeriodic: raise ValueError('exact ExpandedPeriodic required')
    if type(options) is not CylinderBondOptions or type(cylinder_budget) is not CylinderBondBudget or type(crystal_budget) is not CrystalBudget:
        raise ValueError('exact finite cylinder/crystal controls required')
    if type(camera) is not Camera or camera.projection!='orthographic': raise ValueError('orthographic shared Camera required')
    if type(supercell) is not Supercell or type(style) is not CrystalStyle: raise ValueError('exact crystal context controls required')
    if type(displays) not in (tuple,list) or any(type(r) not in (tuple,list) or len(r)!=4 for r in displays):
        raise ValueError('explicit element/radius/RGB/material display rows required')
    displays=tuple(sorted(tuple(r) for r in displays))
    p=expanded.periodic
    if len({r[0] for r in displays})!=len(displays) or {r[0] for r in displays}!={s.element for s in p.sites}:
        raise ValueError('exactly one display row per element required')
    # Partial occupancies remain scientific records; do not depict them as a
    # particular fully occupied disordered realization in this opaque renderer.
    source_occupancy=(nominal_fraction(row.get('_atom_site_occupancy','1')) for row in json.loads(expanded.source_sites_json))
    if any(s.occupancy!=1 for s in p.sites) or any(value!=1 for value in source_occupancy):
        raise ValueError('solid rendering requires explicit fully occupied sites; exact nominal occupancy must equal 1; disorder realization not inferred')
    selection=select_periodic(expanded,cells,bonds=bonds,boundary_policy=boundary_policy,max_atoms=cylinder_budget.max_atoms)
    display_by={r[0]:r[1:] for r in displays}
    atom_displays=tuple(AtomDisplay(a.index,*display_by[a.element]) for a in selection.finite.structure.atoms)
    cyl=prepare_cylinder_bonds(selection.finite.structure,BallStickCamera.from_spatial_camera(camera),atom_displays,
                               options=options,budget=cylinder_budget)
    converted=crystal_input(p,{r[0]:r[2] for r in displays},counts=supercell.counts,start=supercell.start)
    crystal=prepare_crystal(converted.lattice,converted.basis,supercell,camera,reciprocal_two_pi=False,
                            planes=planes,style=style,budget=crystal_budget)
    context=tuple(x for x in crystal.primitives if x.role in ('cell_edge','miller_section','plane_label'))
    cost=(2+cyl.cost[0]+len(context),cyl.cost[1]+sum(len(x.commands) for x in context),cyl.cost[2])
    if cost[0]>cylinder_budget.max_shapes or cost[1]>cylinder_budget.max_commands:
        raise ValueError('combined crystal/solid native budget')
    return PeriodicSolidPlan(expanded,selection,camera,displays,supercell,tuple(planes),style,options,
        cylinder_budget,crystal_budget,cyl,crystal,context,cost)


def _snapshot(n):
    from lxml import etree
    return n,n.tag,dict(n.attrib),etree._Element.text.__get__(n),etree._Element.tail.__get__(n),tuple(_snapshot(c) for c in n)


def _restore(s):
    from lxml import etree
    n,tag,attrs,t,tail,children=s;n.tag=tag;n.attrib.clear();n.attrib.update(attrs)
    etree._Element.text.__set__(n,t);etree._Element.tail.__set__(n,tail)
    for c in tuple(n): n.remove(c)
    for c in children: _restore(c);n.append(c[0])


def _same(s):
    from lxml import etree
    n,tag,attrs,t,tail,children=s
    return n.tag==tag and dict(n.attrib)==attrs and etree._Element.text.__get__(n)==t and etree._Element.tail.__get__(n)==tail and tuple(n)==tuple(c[0] for c in children) and all(_same(c) for c in children)


def emit_periodic_solid(canvas,name,plan):
    from pptx_primitives import Canvas
    from edit_native import set_semantic_metadata, _metadata, _identity
    if not isinstance(canvas,Canvas) or type(name) is not str or not 1<=len(name)<=40: raise ValueError('Canvas and bounded root name required')
    if type(plan) is not PeriodicSolidPlan: raise ValueError('exact PeriodicSolidPlan required')
    expected=prepare_periodic_solid(plan.expanded,plan.selection.requested_cells,plan.camera,plan.displays,
        bonds=plan.selection.source_bonds,boundary_policy=plan.selection.boundary_policy,supercell=plan.supercell,
        planes=plan.planes,style=plan.style,options=plan.options,cylinder_budget=plan.cylinder_budget,crystal_budget=plan.crystal_budget)
    if expected!=plan: raise ValueError('periodic solid differs from complete deterministic replay')
    if any(s.name==name for s in canvas.slide.shapes): raise ValueError('periodic solid root name exists')
    state=_snapshot(canvas.slide._element)
    try:
        shapes=[]
        for prim in plan.context:
            label=f'{name} / context / {prim.role} {prim.key}'
            if prim.commands:
                s=canvas.path(label,prim.commands,(prim.color,prim.opacity) if prim.role=='miller_section' else None,prim.stroke or None,prim.width)
            else: s=canvas.text(label,prim.text,*prim.box,plan.style.label_size_pt,hex_color=prim.color)
            set_semantic_metadata(s,{'role':'periodic_context','primitive':asdict(prim),'source_sha256':plan.expanded.periodic.source_sha256,
                'meaning':'X-ray cell/Miller reference behind opaque sphere/cylinder solids; not a transparent visibility solver'})
            shapes.append(s)
        context=canvas.group(name+' / context',shapes)
        solids=emit_cylinder_bonds(canvas,name+' / solids',plan.cylinders)
        source_by={s.identity:s for s in plan.expanded.periodic.sites};aliases=dict(plan.expanded.site_aliases)
        atommap={i:(identity,cell) for i,identity,cell in plan.selection.finite.source_mapping}
        bondmap={i:(ends,source) for i,ends,source in plan.selection.bond_mapping}
        for s in solids.shapes:
            meta=_metadata(_identity(s._element))
            if meta.get('kind')=='cylinder_bond_atom':
                identity,cell=atommap[meta['identity']];source=source_by[identity]
                meta.update({'periodic_site':identity,'cell':cell,'occupancy':source.occupancy,'periodic_source_sha256':plan.expanded.periodic.source_sha256,
                    'expanded_source_sha256':plan.expanded.sha256,'symmetry_aliases':[asdict(a) for a in aliases[identity]],
                    'display_radius_semantics':'explicit illustrative world radius; not ionic/covalent radius'})
            elif meta.get('kind')=='cylinder_bond_side':
                ends,source=bondmap[meta['bond_identity']]
                meta.update({'periodic_endpoints':ends,'caller_bonds':[asdict(b) for b in source],
                    'periodic_source_sha256':plan.expanded.periodic.source_sha256,'boundary_policy':plan.selection.boundary_policy})
            set_semantic_metadata(s,meta)
        root=canvas.group(name,[context,solids])
        set_semantic_metadata(root,{'kind':'periodic_solid_v1','plan_sha256':plan.sha256,'expanded_source_sha256':plan.expanded.sha256,
            'source_sha256':plan.expanded.periodic.source_sha256,'declarations':json.loads(plan.expanded.declarations_json),
            'lattice':plan.expanded.periodic.lattice,'camera':asdict(plan.camera),'cost':plan.cost,
            'boundary_policy':plan.selection.boundary_policy,'source_mapping':plan.selection.finite.source_mapping,
            'sidecar_required':'PeriodicSolidPlan.record preserves source text, full symmetry operations, aliases, input bonds and uncertainties'})
        parent=root._element.getparent();index=parent.index(root._element);parent.remove(root._element)
        unchanged=_same(state);parent.insert(index,root._element)
        if not unchanged: raise ValueError('existing slide XML or element identity mutated')
        return root
    except BaseException:
        _restore(state)
        raise
