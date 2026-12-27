# SPDX-License-Identifier: MIT
"""Caller-registered periodic scene; scientific records survive native drawing."""
from dataclasses import asdict,dataclass
from hashlib import sha256
import json

from periodic_structure import PeriodicStructure,canonical,crystal_input
from crystal_geometry import (Supercell,CrystalStyle,CrystalBudget,MillerPlane,
    MillerSlice,prepare_crystal,emit_crystal)
from spatial_geometry import Camera


@dataclass(frozen=True)
class PeriodicScene:
    structure:PeriodicStructure
    colors:tuple
    supercell:object
    camera:object
    planes:tuple
    slices:tuple
    style:object
    budget:object
    crystal:object
    representative_shifts:tuple
    bounds:tuple

    @property
    def shape_count(self):return self.crystal.shape_count
    @property
    def path_commands(self):return self.crystal.path_commands
    @property
    def sha256(self):return sha256(canonical(asdict(self)).encode()).hexdigest()


def prepare_periodic_scene(structure,colors,supercell,camera,*,planes=(),slices=(),style=CrystalStyle(),budget=CrystalBudget()):
    if type(structure) is not PeriodicStructure or type(supercell) is not Supercell or type(camera) is not Camera:
        raise ValueError('exact periodic structure, Supercell and Camera required')
    if camera.projection!='orthographic':raise ValueError('periodic point-glyph scene requires orthographic Camera')
    if colors == 'vesta':
        from vesta_palette import periodic_colors
        colors = periodic_colors(sorted({site.element for site in structure.sites}))
    if type(colors) is not dict or type(planes) not in (list,tuple) or type(slices) not in (list,tuple):raise ValueError('explicit colours/plane/slice sequences required')
    if type(style) is not CrystalStyle or type(budget) is not CrystalBudget:raise ValueError('exact crystal style/budget required')
    if len(structure.sites)>64:raise ValueError('CrystalGeometry basis limit 64; import record remains available')
    converted=crystal_input(structure,colors,counts=supercell.counts,start=supercell.start)
    prepared=prepare_crystal(converted.lattice,converted.basis,converted.supercell,camera,
        reciprocal_two_pi=False,planes=planes,slices=slices,style=style,budget=budget,
        source_fractions=tuple(s.fractional for s in structure.sites) if slices else None)
    boxes=[]
    for p in prepared.primitives:
        if p.box:
            x,y,w,h=p.box;boxes.append((x,y,x+w,y+h))
        if p.commands:
            points=[(r[i],r[i+1]) for r in p.commands for i in range(1,len(r),2)]
            if points:boxes.append((min(x for x,y in points),min(y for x,y in points),max(x for x,y in points),max(y for x,y in points)))
    bounds=(min(b[0] for b in boxes),min(b[1] for b in boxes),max(b[2] for b in boxes),max(b[3] for b in boxes))
    return PeriodicScene(structure,tuple(sorted(colors.items())),supercell,camera,tuple(planes),tuple(slices),style,budget,prepared,
        converted.source_image_shifts,bounds)


def _snapshot(n):
    from lxml import etree
    return n,n.tag,dict(n.attrib),etree._Element.text.__get__(n),etree._Element.tail.__get__(n),tuple(_snapshot(c) for c in n)


def _restore(s):
    from lxml import etree
    n,tag,attrs,t,tail,children=s;n.tag=tag;n.attrib.clear();n.attrib.update(attrs)
    etree._Element.text.__set__(n,t);etree._Element.tail.__set__(n,tail)
    for c in tuple(n):n.remove(c)
    for c in children:_restore(c);n.append(c[0])


def _same(s):
    from lxml import etree
    n,tag,attrs,t,tail,children=s
    return n.tag==tag and dict(n.attrib)==attrs and etree._Element.text.__get__(n)==t and etree._Element.tail.__get__(n)==tail and tuple(n)==tuple(c[0] for c in children) and all(_same(c) for c in children)


def compact_record(structure,limit=15000):
    """A record small enough for 16 KiB native metadata, or None if not needed.

    High-symmetry CIFs expand to hundreds of symmetry aliases inside
    ``source_details``; the full record can exceed the per-object metadata
    limit.  The compact form keeps every scientific field (lattice, sites,
    source text and SHA, symmetry, provenance) and replaces only
    ``source_details`` with a protocol tag plus the SHA-256 of the full
    details, so the omission is itself verifiable.  It is re-sealed under the
    record integrity hash and still round-trips through
    ``PeriodicStructure.from_record``.  Returns ``(record, sidecar)`` where
    ``sidecar`` is the unmodified full record to be written next to the deck;
    returns ``(None, None)`` when the full record already fits.
    """
    full=structure.record()
    if len(canonical(full).encode('utf-8'))<=limit:return None,None
    details=structure.source_details
    compact=dict(full)
    compact['source_details']=canonical({'omitted':'source_details','protocol':(json.loads(details) or {}).get('protocol',None),
        'source_details_sha256':sha256(details.encode('utf-8')).hexdigest(),
        'note':'full source_details preserved in the deck sidecar; this record keeps lattice, sites, source text/SHA and symmetry'})
    compact.pop('integrity_sha256')
    compact['integrity_sha256']=sha256(canonical(compact).encode('utf-8')).hexdigest()
    PeriodicStructure.from_record(compact)  # re-seal must validate exactly
    return compact,full


def emit_periodic_scene(canvas,name,plan,*,sidecar=False):
    """Exact replay before mutation, one native group, whole old slide protected.

    ``sidecar=True`` returns ``(group, full_record_or_None)``: for records that
    exceed the 16 KiB metadata limit the in-object record is the compact,
    re-sealed form and the caller must write ``full_record`` to the sidecar.
    """
    from pptx_primitives import Canvas
    from edit_native import set_semantic_metadata
    if not isinstance(canvas,Canvas) or type(name) is not str or not name.strip() or len(name)>60:raise ValueError('Canvas and bounded component name required')
    if type(plan) is not PeriodicScene or prepare_periodic_scene(plan.structure,dict(plan.colors),plan.supercell,plan.camera,
            planes=plan.planes,slices=plan.slices,style=plan.style,budget=plan.budget)!=plan:raise ValueError('periodic scene differs from deterministic source replay')
    if any(s.name==name for s in canvas.slide.shapes):raise ValueError('periodic component name exists')
    embedded,full_record=compact_record(plan.structure)
    record=embedded if embedded is not None else plan.structure.record()
    root=canvas.slide._element;state=_snapshot(root)
    try:
        # Atom-site IDs are file data, not formula shorthand. Other authored
        # annotations still follow the normal scientific text conventions.
        group=emit_crystal(canvas,name,plan.crystal,literal_site_labels=True)
        ns={'p':'http://schemas.openxmlformats.org/presentationml/2006/main'}
        for shape in group.shapes:
            match=shape.name.split(' / ',1)[-1].split(' ')
            if match[0] in ('atom_point','atom_label','slice_atom_mark'):
                atom=plan.crystal.atoms[int(match[-1])];site=plan.structure.sites[atom.basis_index]
                set_semantic_metadata(shape,{'role':match[0],'periodic_site':site.identity,'source_sha256':plan.structure.source_sha256,
                    'source_site':asdict(site),'cell':atom.cell,'display_fractional':atom.fractional,'world':atom.world,
                    **({'slice_membership':atom.slices} if plan.slices else {}),
                    'pbc':plan.structure.pbc,'unit':plan.structure.unit,'glyph':'site marker, not a fully occupied atom or inferred bond'})
        metadata={'role':'periodic_structure','periodic_protocol':1,'plan_sha256':plan.sha256,
            'periodic_structure':record,'representative_shifts':plan.representative_shifts,
            'display_supercell':asdict(plan.supercell),'camera':asdict(plan.camera),'shape_count':plan.shape_count,
            'path_commands':plan.path_commands,'meaning':'half-open source site replicas; occupancy retained, point-glyph X-ray display; no symmetry/bond inference'}
        if plan.slices:metadata['miller_slices']=[asdict(s) for s in plan.slices]
        if full_record is not None:
            metadata['record_form']='compact'
            metadata['source_details_sidecar_required']=True
            metadata['source_details_sha256']=json.loads(record['source_details'])['source_details_sha256']
        set_semantic_metadata(group,metadata)
        parent=group._element.getparent();index=parent.index(group._element);parent.remove(group._element)
        unchanged=_same(state);parent.insert(index,group._element)
        if not unchanged:raise ValueError('prior whole slide mutated')
        return (group,full_record) if sidecar else group
    except BaseException:_restore(state);raise


def register_periodic_structure_scene(registry,PreparedGeometry,*,budget=CrystalBudget(),kind='periodic_structure'):
    if type(budget) is not CrystalBudget:raise ValueError('exact CrystalBudget required')
    def keys(value,allowed,required=()):
        if type(value) is not dict or set(value)-set(allowed) or set(required)-set(value):raise ValueError('unknown or missing periodic scene fields')
    def prepare(g,context):
        keys(g,('structure','colors','supercell','camera','planes','slices','style','site_callouts'),('structure','colors','camera'))
        structure=PeriodicStructure.from_record(g['structure'])
        raw=g['camera'];keys(raw,Camera.__dataclass_fields__)
        camera=dict(raw);camera['origin']=context.point(*raw.get('origin',(0,0)));camera['scale']=context.numeric(raw.get('scale',1))*context.scale
        for k in ('azimuth','elevation','focal_distance','near'):
            if k in camera:camera[k]=context.numeric(camera[k])
        raw=g.get('supercell',{'counts':[1,1,1]});keys(raw,('counts','start'),('counts',))
        def integer(v):
            n=context.numeric(v)
            if not n.is_integer():raise ValueError('supercell integer expression required')
            return int(n)
        supercell=Supercell(tuple(integer(v) for v in raw['counts']),tuple(integer(v) for v in raw.get('start',(0,0,0))))
        planes=[];slices=[]
        for key,cls,target in (('planes',MillerPlane,planes),('slices',MillerSlice,slices)):
            raw=g.get(key,[])
            if type(raw) is not list or len(raw)>budget.max_planes:raise ValueError('plane/slice sequence budget')
            for r in raw:
                keys(r,cls.__dataclass_fields__);r=dict(r);r['hkl']=tuple(integer(v) for v in r['hkl'])
                for k in ('offset','lower','upper','opacity'):
                    if k in r:r[k]=context.numeric(r[k])
                target.append(cls(**r))
        raw=g.get('style',{});keys(raw,CrystalStyle.__dataclass_fields__);style={**asdict(CrystalStyle()),**raw}
        for k in ('atom_radius_px','label_size_pt','edge_width_pt'):
            if k in style:style[k]=context.numeric(style[k])*context.scale
        if 'label_offset' in style:style['label_offset']=tuple(context.numeric(v)*context.scale for v in style['label_offset'])
        if style.get('annotation_origin') is not None:style['annotation_origin']=context.point(*style['annotation_origin'])
        if min(context.max_shapes,context.max_path_commands)<1:raise ValueError('periodic scene native budget exhausted')
        effective=CrystalBudget(**{**asdict(budget),'max_shapes':max(1,min(budget.max_shapes,context.max_shapes)),
            'max_commands':max(1,min(budget.max_commands,context.max_path_commands))})
        p=prepare_periodic_scene(structure,g['colors'],supercell,Camera(**camera),planes=planes,slices=slices,style=CrystalStyle(**style),budget=effective)
        # The compact re-sealed record used inside metadata is derived here so
        # the compiler can write the full record to a sidecar when needed.
        embedded,full=compact_record(p.structure)
        if 'site_callouts' in g:
            if context.scale!=1 or tuple(context.translation)!=(0,0):raise ValueError('Site callouts require a fixed final-page crystal')
            from periodic_site_labels import prepare as prepare_callouts
            p=prepare_callouts(p,g['site_callouts'])
        geometry=PreparedGeometry(p,p.bounds,p.path_commands,p.shape_count,
            sidecar_records=(('periodic_structure',full),) if full is not None else ())
        return geometry
    def emit(canvas,identity,payload,style):
        if type(payload) is PeriodicScene:return emit_periodic_scene(canvas,identity,payload)
        from periodic_site_labels import RoutedSites,emit as emit_callouts
        if type(payload) is not RoutedSites:raise ValueError('Unknown periodic scene payload')
        return emit_callouts(canvas,identity,payload)
    return registry.register(kind,prepare,emit)
