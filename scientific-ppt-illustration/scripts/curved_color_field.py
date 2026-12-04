# SPDX-License-Identifier: MIT
"""Opt-in bounded interior field undercoats for opaque R11 curved sweeps.

Coverage is compositing assistance inside the already accepted native contour,
not a new geometric surface, physical shader, or calibrated Office AA model.
"""
from dataclasses import asdict,dataclass,replace
from hashlib import sha256
import json
from math import hypot
from curved_sweep import (SweepPlan,SweepLayer,SweepCost,SweepAppearance,SweepTolerance,
    SweepBudget,prepare_curved_sweep,_emit_verified_curved_sweep,_num,_json)
from native_color_field import compile_field,lattice_frame
from path_geometry import flatten_path

MODEL='curved-field-interior-undercoat-v1'


@dataclass(frozen=True)
class CurvedFieldOptions:
    mode: str = 'interior-cover'
    width_px: float = .55
    guard_px: float = .025
    flatten_px: float = .003
    max_covers: int = 64
    max_shapes: int = 140
    max_commands: int = 16000
    max_stops: int = 4400
    max_work: int = 500000

    def __post_init__(self):
        if self.mode not in ('ambient-underlay','interior-cover'):raise ValueError('unknown curved field mode')
        for key,lo,hi in (('width_px',.05,1.5),('guard_px',.01,.25),('flatten_px',.0005,.01)):
            object.__setattr__(self,key,_num(getattr(self,key),key,lo,hi))
        if self.guard_px<3*self.flatten_px+.002:raise ValueError('native guard must exceed flatten/quantization allowance')
        for key in ('max_covers','max_shapes','max_commands','max_stops','max_work'):
            value=getattr(self,key)
            if type(value) is not int or not 0<=value<=500000:raise ValueError('invalid curved field budget '+key)
        if self.max_covers>128:raise ValueError('cover count cap <=128 required')


@dataclass(frozen=True)
class CurvedFieldPlan:
    baseline: SweepPlan
    options: CurvedFieldOptions
    layers: tuple
    cost: SweepCost
    canonical_evidence: str

    @property
    def sweep(self):return self.baseline.sweep
    @property
    def camera(self):return self.baseline.camera
    @property
    def appearance(self):return self.baseline.appearance
    @property
    def contour(self):return self.baseline.contour
    @property
    def bounds(self):return self.baseline.bounds
    @property
    def anchors(self):return self.baseline.anchors
    @property
    def evidence(self):return json.loads(self.canonical_evidence)
    def record(self):
        return json.loads(_json({'model':MODEL,'baseline':self.baseline.record(),'options':asdict(self.options),
            'layers':asdict(self)['layers'],'cost':asdict(self.cost),'evidence':self.evidence}))
    @property
    def sha256(self):return sha256(_json(self.record()).encode()).hexdigest()


def _quantized(commands):
    return tuple((row[0],*(round(v*1016)/1016 for v in row[1:])) for row in commands)


def _polygon(commands,tolerance,charge):
    from shapely.geometry import Polygon
    flat=flatten_path(_quantized(commands),tolerance=tolerance,max_points=20000,max_subdivisions=20000)
    charge(flat.point_count+flat.subdivisions)
    if len(flat.subpaths)!=1 or not flat.subpaths[0].closed:raise ValueError('one closed native contour required')
    polygon=Polygon(flat.subpaths[0].points)
    if polygon.is_empty or not polygon.is_valid or polygon.area<.0001:raise ValueError('ambiguous native patch region')
    return polygon


def _ring_commands(layer):
    # A side-gradient has M / negative cubic / 8 front ring cubics / positive
    # reverse cubic / 8 start ring cubics / Z. This protocol is checked here.
    rows=layer.commands
    if len(rows)!=20 or rows[0][0]!='M' or any(r[0]!='C' for r in rows[1:19]) or rows[-1]!=('Z',):
        raise ValueError('unrecognized R11 patch partition; refuse inferred seam')
    return (('M',*rows[1][-2:]),*rows[2:10])


def _commands(polygon):
    # Canonical ring order makes frozen source replay independent of GEOS start.
    points=[]
    for p in tuple(polygon.exterior.coords)[:-1]:
        p=tuple(round(v*1016)/1016 for v in p)
        if not points or points[-1]!=p:points.append(p)
    if points and points[0]==points[-1]:points.pop()
    if len(points)<3:raise ValueError('native cover polygon collapses')
    points=tuple(points)
    area=sum(a[0]*b[1]-b[0]*a[1] for a,b in zip(points,points[1:]+points[:1]))
    if area<0:points=points[::-1]
    start=min(range(len(points)),key=lambda i:points[i]);points=points[start:]+points[:start]
    return (('M',*points[0]),*(('L',*p) for p in points[1:]),('Z',))


def _prepare_from_baseline(baseline,options):
    if type(options) is not CurvedFieldOptions:raise ValueError('exact CurvedFieldOptions required')
    options=CurvedFieldOptions(**asdict(options))
    underlay=baseline.layers[0]
    if underlay.role!='continuous-side' or underlay.commands!=baseline.contour:raise ValueError('continuous source contour missing')
    ambient=''.join(f'{round(int(baseline.appearance.base_rgb[i:i+2],16)*baseline.appearance.ambient):02X}' for i in (0,2,4))
    layers=[replace(underlay,fill=ambient)];covers=[];records=[];work=baseline.cost.work
    def charge(n):
        nonlocal work
        work+=n
        if work>options.max_work:raise ValueError('curved field work budget exceeded')
    patches=[l for l in baseline.layers if l.role=='side-gradient']
    runtime={'geometry':'not required'}
    if options.mode=='interior-cover':
        try:
            import shapely
            from shapely.geometry import LineString
        except ImportError as error:
            raise ImportError('interior-cover requires optional verified Shapely geometry runtime') from error
        runtime={'Shapely':shapely.__version__,'GEOS':shapely.geos_version_string}
        contour=_polygon(baseline.contour,options.flatten_px,charge)
        inset=options.guard_px+2*options.flatten_px+.002
        guarded=contour.buffer(-inset,quad_segs=8,join_style='mitre')
        if guarded.is_empty or not guarded.is_valid:raise ValueError('native contour has no safe interior')
        for index,(left,right) in enumerate(zip(patches,patches[1:])):
            if len(covers)>=options.max_covers:raise ValueError('curved field cover budget exceeded')
            ring=flatten_path(_quantized(_ring_commands(left)),tolerance=options.flatten_px,max_points=2000,max_subdivisions=2000)
            charge(ring.point_count+ring.subdivisions)
            # Owner and neighbor only: never a broad all-scene cover.
            left_region=_polygon(left.commands,options.flatten_px,charge)
            right_region=_polygon(right.commands,options.flatten_px,charge)
            adjacent=left_region.union(right_region)
            strip=LineString(ring.subpaths[0].points).buffer(options.width_px/2,cap_style='flat',join_style='round',quad_segs=8)
            clipped=strip.intersection(adjacent).intersection(guarded)
            if clipped.is_empty or clipped.geom_type!='Polygon' or clipped.interiors or not clipped.is_valid:
                raise ValueError('interface cover is empty, fragmented or ambiguous')
            charge(len(clipped.exterior.coords))
            # Remove sub-lattice clipping chatter before integer serialization;
            # no make_valid/automatic repair. Validate the final integer region.
            clipped=clipped.simplify(options.flatten_px,preserve_topology=True)
            commands=_commands(clipped)
            # Check the actual emitted integer polygon, not only floating clip.
            native=_polygon(commands,options.flatten_px,charge)
            if not contour.covers(native) or not adjacent.buffer(2*options.flatten_px).covers(native):
                raise ValueError('quantized cover escapes original contour or adjacent ownership')
            clearance=native.distance(contour.boundary)
            if clearance<options.guard_px-.0015:raise ValueError('native cover guard collapsed')
            field=compile_field(left.fill.field,left.fill.ramp,lattice_frame(commands))
            covers.append(SweepLayer('field-interface-undercoat',commands,field,left.interval))
            records.append({'interface':index,'owner_interval':left.interval,'neighbor_interval':right.interval,
                'owner_field':left.fill.field,'owner_ramp':asdict(left.fill.ramp),
                'cover_simplify_tolerance_px':options.flatten_px,
                'pre_quantization_inset_px':inset,
                'native_clearance_to_flattened_contour_px':clearance,'area_px2':native.area,
                'commands':len(commands),'stops':len(field.stops),'new_patch_count':0})
    layers.extend(covers);layers.extend(baseline.layers[1:])
    cost=SweepCost(len(layers)+1,sum(len(l.commands) for l in layers),
        sum(len(l.fill.stops) if not isinstance(l.fill,str) else 0 for l in layers),baseline.cost.patches,work)
    for key in ('shapes','commands','stops','work'):
        if getattr(cost,key)>getattr(options,'max_'+key):raise ValueError('curved field '+key+' budget exceeded')
    evidence={**baseline.evidence,'color_field':{'model':MODEL,'options':asdict(options),'baseline_sha256':baseline.sha256,
        'source_contour_unchanged':True,'original_gradient_paths_and_fields_unchanged':True,
        'underlay_rgb':ambient,'underlay_basis':'same source base_rgb * ambient lower diffuse level',
        'cover_count':len(covers),'covers':records,'runtime':runtime,
        'scope':'covers live below original gradients, inside guarded native side contour and adjacent patch union; no silhouette expansion',
        'pixel_seam_qualification':'not run; actual PowerPoint required'}}
    return CurvedFieldPlan(baseline,options,tuple(layers),cost,_json(evidence))


def prepare_curved_color_field(sweep,camera,*,appearance=SweepAppearance(),tolerance=SweepTolerance(),
                               budget=SweepBudget(),options=CurvedFieldOptions()):
    baseline=prepare_curved_sweep(sweep,camera,appearance=appearance,tolerance=tolerance,budget=budget)
    return _prepare_from_baseline(baseline,options)


def emit_curved_color_field(canvas,name,plan):
    if type(plan) is not CurvedFieldPlan:raise ValueError('exact frozen curved field plan required')
    baseline=plan.baseline
    expected=prepare_curved_color_field(baseline.sweep,baseline.camera,appearance=baseline.appearance,
        tolerance=baseline.tolerance,budget=baseline.budget,options=plan.options)
    if expected!=plan:raise ValueError('curved field plan differs from deterministic source replay')
    return _emit_verified_curved_sweep(canvas,name,plan)
