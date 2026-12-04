# SPDX-License-Identifier: MIT
"""Bounded annotation composition for an unchanged explicit crystal plan.

World sites, direct vectors, sections and camera never move for typography.
All distances below are final page logical px; text sizes are typographic pt.
The crystal's legacy edge_width_pt field is passed unchanged to Canvas.paint,
whose effective emitted width is logical px. Footprints follow that encoding.
Optional Shapely is loaded at prepare, not at module import.
"""
from dataclasses import asdict,dataclass,fields,is_dataclass,replace
from itertools import islice
from math import cos,hypot,isfinite,pi

from crystal_geometry import PreparedCrystal,prepare_crystal,emit_crystal
from font_metrics import FontFace,TextRun,font_face,measure_text
from label_layout import LabelSpec,layout_labels
from planar_geometry import PolygonRegion
from route_paths import RouteRequest,route_requests
from scene_curve_arrows import external_curve_geometry


class AnnotationError(ValueError):pass
class AnnotationBudgetError(AnnotationError):pass


def _number(v,label,low=0,high=10000):
    if type(v) not in (int,float) or not isfinite(v) or not low<=v<=high:raise AnnotationError(label+' outside finite domain')
    return float(v)


def _items(values,cap,label):
    try:result=tuple(islice(iter(values),cap+1))
    except TypeError as error:raise AnnotationError(label+' must be bounded iterable') from error
    if len(result)>cap:raise AnnotationBudgetError(label+' exceeds finite cap')
    return result


def _id(value):
    if type(value) is not str or not value or len(value)>128 or any(ord(c)<32 for c in value):raise AnnotationError('invalid source identity')
    return value


def _same(a,b):
    if type(a) is not type(b):return False
    if is_dataclass(b):return all(_same(getattr(a,f.name),getattr(b,f.name)) for f in fields(b))
    if type(b) is tuple:return len(a)==len(b) and all(_same(x,y) for x,y in zip(a,b))
    return a==b


def _runs(value):
    if type(value) is str:value=(TextRun(value),)
    value=_items(value,32,'text runs')
    if not value or any(type(r) is not TextRun for r in value):raise AnnotationError('requires TextRun records')
    if sum(len(r.text) for r in value)>512:raise AnnotationBudgetError('annotation character cap exceeded')
    return value


def _font_style(style):
    """Map exactly representable native styles; refuse silent face changes."""
    if type(style) is not str:raise AnnotationError('font style identity must be text')
    normalized=' '.join(style.casefold().replace('_',' ').split())
    if normalized in ('regular','normal','book','roman'):return False,False
    tokens=set(normalized.split())
    if tokens and tokens<={'bold','italic'}:return 'bold' in tokens,'italic' in tokens
    raise AnnotationError('font style cannot be represented without substitution: '+style)


def _canonical_font(face):
    if type(face) is not FontFace:raise AnnotationError('font must be an exact FontFace')
    if type(face.path) is not str or type(face.family) is not str or type(face.style) is not str:
        raise AnnotationError('font identity fields must be text')
    if type(face.index) is not int or type(face.fallback) is not bool or type(face.requested_family) is not str:
        raise AnnotationError('font identity options are invalid')
    try:actual=font_face(face.path,index=face.index,requested_family=face.requested_family,fallback=face.fallback)
    except (OSError,ValueError,TypeError) as error:raise AnnotationError('font file identity cannot be verified') from error
    if actual.path!=face.path or actual.family!=face.family or actual.style!=face.style:
        raise AnnotationError('font identity does not match actual file path/index/family/style')
    _font_style(actual.style)
    return actual


@dataclass(frozen=True)
class FixedText:
    """Caller-owned fixed parameter/protected frame; page px, font size pt."""
    identity: str
    text: object
    frame: tuple
    size: float=10
    color: str='334C5C'
    background: str='F3F6F8'
    def __post_init__(self):
        _id(self.identity);object.__setattr__(self,'text',_runs(self.text))
        frame=_items(self.frame,4,'fixed frame')
        if len(frame)!=4:raise AnnotationError('fixed frame requires x0,y0,x1,y1')
        for x in frame:_number(x,'fixed coordinate')
        if frame[2]<=frame[0] or frame[3]<=frame[1]:raise AnnotationError('fixed frame has no area')
        object.__setattr__(self,'frame',tuple(float(x) for x in frame));_number(self.size,'fixed font size',4,32)
        for c in (self.color,self.background):
            if type(c) is not str or len(c)!=6:raise AnnotationError('requires RGB hex')
            try:int(c,16)
            except ValueError as error:raise AnnotationError('requires RGB hex') from error


@dataclass(frozen=True)
class AnnotationBudget:
    max_labels: int=64
    max_obstacles: int=256
    max_candidates: int=16384
    max_route_calls: int=512
    max_route_nodes: int=180
    max_visibility_edges: int=300000
    max_search_states: int=100000
    max_checks: int=2000000
    max_shapes: int=5000
    max_commands: int=12000
    def __post_init__(self):
        for key in self.__dataclass_fields__:
            v=getattr(self,key)
            if type(v) is not int or not 1<=v<=getattr(type(self),key):raise AnnotationBudgetError(key+' must be positive int no larger than default')
        if self.max_route_nodes<2:raise AnnotationBudgetError('max_route_nodes must be >=2')


@dataclass(frozen=True)
class AnnotationOptions:
    canvas: tuple=(1200,675)
    clearance_px: float=2.
    leader_width_px: float=.65
    font_size_pt: float=9.
    gap_steps: tuple=(12.,30.,60.,100.,160.)
    directions: tuple=('NE','SE','NW','SW','E','W','N','S')
    attachment_radius_px: float=14.
    ordering: str='best'
    def __post_init__(self):
        canvas=_items(self.canvas,2,'canvas')
        if len(canvas)!=2:raise AnnotationError('canvas requires width,height')
        for v in canvas:_number(v,'canvas extent',100,4000)
        object.__setattr__(self,'canvas',tuple(float(x) for x in canvas))
        _number(self.clearance_px,'clearance',.2,12);_number(self.leader_width_px,'leader width',.1,4)
        _number(self.font_size_pt,'label font size',4,24);_number(self.attachment_radius_px,'attachment radius',2,40)
        gaps=_items(self.gap_steps,8,'gaps')
        if not gaps:raise AnnotationError('requires finite gap candidates')
        for g in gaps:_number(g,'candidate gap',2,300)
        object.__setattr__(self,'gap_steps',tuple(float(x) for x in gaps))
        d=_items(self.directions,8,'directions')
        if not d or len(set(d))!=len(d) or any(x not in ('NE','SE','NW','SW','N','S','E','W') for x in d):raise AnnotationError('invalid candidate directions')
        object.__setattr__(self,'directions',d)
        if self.ordering not in ('best','source','sites','reverse','long_first'):raise AnnotationError('invalid ordering strategy')


@dataclass(frozen=True)
class Obstacle:
    identity: str
    role: str
    polygons: tuple
    width_px: float
    policy: str='protect_ink'


@dataclass(frozen=True)
class LabelRequest:
    identity: str
    role: str
    source_key: str
    text: tuple
    color: str
    anchor: tuple
    metrics: object
    attachment_ids: tuple


@dataclass(frozen=True)
class AnnotationPlacement:
    identity: str
    frame: tuple
    direction: str
    points: tuple
    attachment_ids: tuple
    attachment_radius_px: float
    score: float
    length_px: float
    bends: int
    xray_crossings: tuple=()


@dataclass(frozen=True)
class PreparedAnnotations:
    crystal: PreparedCrystal
    font: FontFace
    fixed: tuple
    overrides: tuple
    options: AnnotationOptions
    budget: AnnotationBudget
    obstacles: tuple
    requests: tuple
    placements: tuple
    unplaced: tuple
    fixed_metrics: tuple
    counters: tuple
    strategy: str='source'
    @property
    def shape_count(self):
        return 2+sum(not p.text for p in self.crystal.primitives)+2*len(self.fixed)+2*len(self.placements)
    @property
    def path_commands(self):
        return sum(len(p.commands) for p in self.crystal.primitives if not p.text)+sum(len(p.points) for p in self.placements)
    def record(self):return {'protocol':'crystal_annotations_v1',**asdict(self),'shape_count':self.shape_count,
        'path_commands':self.path_commands,'limits':('FreeType_not_PowerPoint_glyph_calibration','orthographic_xray_not_exact_occlusion',
        'source_attachment_disks_are_explicit_local_exemptions','finite_greedy_candidates_not_global_optimum','no_scientific_site_motion')}


def _region(g):return PolygonRegion.from_geometry(g,max_vertices=20000)


def _parts(polygons):
    from shapely.geometry import Polygon,MultiPolygon
    parts=tuple(Polygon(shell,holes) for shell,holes in polygons)
    return _region(parts[0] if len(parts)==1 else MultiPolygon(parts))


def _native(points):
    x=min(p[0] for p in points);y=min(p[1] for p in points)
    w=max(.1,max(p[0] for p in points)-x);h=max(.1,max(p[1] for p in points)-y)
    return tuple((round(x*10160)/10160+round((p[0]-x)*1000)*round(w*10160)/10160/round(w*1000),
        round(y*10160)/10160+round((p[1]-y)*1000)*round(h*10160)/10160/round(h*1000)) for p in points)


def crystal_obstacles(crystal,*,fixed=()):
    """Full native-width footprints; section fills are explicit soft regions."""
    try:from shapely.geometry import LineString,box,Polygon
    except ImportError as error:raise ImportError('crystal annotations require the optional Shapely geometry runtime') from error
    _canonical_crystal(crystal)
    fixed=_items(fixed,16,'fixed blocks')
    if any(type(f) is not FixedText for f in fixed):raise AnnotationError('obstacle fixed frames require FixedText')
    result=[]
    for p in crystal.primitives:
        if p.text:continue
        identity=p.role+':'+p.key;width=p.width
        if p.commands:
            parts=[];points=[]
            for row in p.commands:
                if row[0]=='M':
                    if len(points)>1:parts.append(LineString(_native(points)))
                    points=[row[1:]]
                elif row[0]=='L':points.append(row[1:])
                elif row[0]=='Z':points.append(points[0])
                else:raise AnnotationError('crystal obstacle path requires M/L/Z')
            if len(points)>1:parts.append(LineString(_native(points)))
            from shapely.ops import unary_union
            g=unary_union(parts).buffer((width/2+.002)/cos(pi/32),quad_segs=8)
            if p.role=='miller_section':
                fill=Polygon(tuple(row[1:] for row in p.commands if row[0] in ('M','L')))
                result.append(Obstacle(identity+':fill',p.role,_region(fill).polygons,0,'occludable_fill'))
        else:
            x,y,w,h=p.box;x,y,w,h=(round(v*10160)/10160 for v in (x,y,w,h))
            # Whole ellipse box is deliberately conservative, including all
            # glyph/ring ink and the complete native point extent.
            g=box(x-width/2,y-width/2,x+w+width/2,y+h+width/2)
        result.append(Obstacle(identity,p.role,_region(g).polygons,width))
    for f in fixed:result.append(Obstacle('fixed:'+f.identity,'protected_text',_region(box(*f.frame)).polygons,0))
    return tuple(result)


def _canonical_crystal(c):
    if type(c) is not PreparedCrystal:raise AnnotationError('requires exact PreparedCrystal')
    if type(c.primitives) is not tuple or len(c.primitives)>8191:raise AnnotationBudgetError('invalid crystal input cost')
    expected=prepare_crystal(c.lattice,c.basis,c.supercell,c.camera,reciprocal_two_pi=c.reciprocal_two_pi,
        planes=c.planes,slices=c.slices,markers=c.markers,style=c.style,budget=c.budget)
    if not _same(c,expected):raise AnnotationError('crystal differs from canonical source replay')


def prepare_annotations(crystal,font,*,fixed=(),overrides=(),options=AnnotationOptions(),budget=AnnotationBudget()):
    """Plan all source labels; unplaced results remain explicit and non-emittable."""
    try:from shapely.geometry import Point,LineString,box
    except ImportError as error:raise ImportError('crystal annotations require the optional Shapely geometry runtime') from error
    _canonical_crystal(crystal)
    font=_canonical_font(font)
    if type(font) is not FontFace or type(options) is not AnnotationOptions or type(budget) is not AnnotationBudget:
        raise AnnotationError('requires exact font/options/budget')
    options=AnnotationOptions(**asdict(options));budget=AnnotationBudget(**asdict(budget))
    for primitive in crystal.primitives:
        if primitive.text:continue
        points=tuple(row[1:] for row in primitive.commands if row[0] in ('M','L'))
        if primitive.box:
            x,y,w,h=primitive.box;points=((x,y),(x+w,y+h))
        if any(not (0<=x<=options.canvas[0] and 0<=y<=options.canvas[1]) for x,y in points):
            raise AnnotationError('projected scientific geometry outside declared page')
    fixed=_items(fixed,16,'fixed blocks')
    if any(type(f) is not FixedText for f in fixed) or len({f.identity for f in fixed})!=len(fixed):raise AnnotationError('fixed texts require unique FixedText identities')
    fixed=tuple(FixedText(f.identity,f.text,f.frame,f.size,f.color,f.background) for f in fixed)
    overrides=_items(overrides,budget.max_labels,'overrides');replace_text={}
    for key,runs in overrides:
        _id(key)
        if key in replace_text:raise AnnotationError('duplicate label override identity')
        replace_text[key]=_runs(runs)
    overrides=tuple(sorted(replace_text.items()))
    if options.ordering=='best':
        trials=[];totals={'candidates':0,'route_calls':0,'visibility_edges':0,'checks':0}
        caps={'candidates':'max_candidates','route_calls':'max_route_calls','visibility_edges':'max_visibility_edges','checks':'max_checks'}
        for mode in ('source','sites','reverse','long_first'):
            remaining={cap:getattr(budget,cap)-totals[key] for key,cap in caps.items()}
            if min(remaining.values())<1:raise AnnotationBudgetError('ordering attempts exhaust total budget')
            trial=prepare_annotations(crystal,font,fixed=fixed,overrides=overrides,
                options=replace(options,ordering=mode),budget=replace(budget,**remaining))
            trials.append(trial)
            for key in totals:totals[key]+=dict(trial.counters)[key]
        chosen=min(trials,key=lambda t:(len(t.unplaced),sum(p.score for p in t.placements),t.strategy))
        return replace(chosen,options=options,budget=budget,counters=tuple(sorted(totals.items())))
    obstacles=crystal_obstacles(crystal,fixed=fixed)
    if len(obstacles)>budget.max_obstacles:raise AnnotationBudgetError('obstacle budget exceeded')
    hard=tuple((o,_parts(o.polygons).to_geometry()) for o in obstacles if o.policy=='protect_ink')
    if any(not (0<=f.frame[0]<f.frame[2]<=options.canvas[0] and 0<=f.frame[1]<f.frame[3]<=options.canvas[1]) for f in fixed):raise AnnotationError('fixed text outside canvas')
    for i,f in enumerate(fixed):
        frame=box(*f.frame)
        if any(o.role!='protected_text' and frame.intersects(g) for o,g in hard):
            raise AnnotationError('fixed parameter/protected text intersects scientific ink: '+f.identity)
        if any(frame.intersects(box(*other.frame)) for other in fixed[:i]):raise AnnotationError('fixed protected frames overlap')
    fixed_metrics=[]
    for f in fixed:
        metrics=measure_text(f.text,font,size=f.size,padding=(4,3,4,3))
        if metrics.box_size[0]>f.frame[2]-f.frame[0] or metrics.box_size[1]>f.frame[3]-f.frame[1]:raise AnnotationError('fixed text does not fit full measured frame: '+f.identity)
        fixed_metrics.append(metrics)
    requests=[]
    for p in crystal.primitives:
        if not p.text:continue
        key=p.role+':'+p.key;text=replace_text.get(key,(TextRun(p.text),))
        if p.role=='atom_label':anchor=crystal.atoms[int(p.key)].screen[:2]
        elif p.role=='basis_axis_label':
            f=tuple(v+(.5 if i==int(p.key) else 0) for i,v in enumerate(crystal.supercell.start))
            anchor=crystal.camera.project(crystal.lattice.world(f))[:2]
        elif p.role=='plane_label':
            pts=crystal.sections[int(p.key)].screen;anchor=tuple(sum(v[k] for v in pts)/len(pts) for k in (0,1))
        else:anchor=crystal.camera.project(crystal.lattice.world(crystal.markers[int(p.key)].fractional))[:2]
        attached=tuple(o.identity for o,g in hard if o.role!='protected_text' and o.policy!='protected_text' and g.buffer(.005).covers(Point(anchor)))
        metrics=measure_text(text,font,size=options.font_size_pt,padding=(4,3,4,3),layout_margin=3.)
        requests.append(LabelRequest(key,p.role,p.key,text,p.color,anchor,metrics,attached))
    if len(requests)>budget.max_labels:raise AnnotationBudgetError('label budget exceeded')
    if set(replace_text)-{r.identity for r in requests}:raise AnnotationError('override refers to unknown scientific source')
    counts={'candidates':0,'route_calls':0,'visibility_edges':0,'checks':0};placements=[];unplaced=[]
    def charge(name,n=1):
        counts[name]+=n
        if counts[name]>getattr(budget,{'candidates':'max_candidates','route_calls':'max_route_calls','visibility_edges':'max_visibility_edges','checks':'max_checks'}[name]):
            raise AnnotationBudgetError(name+' budget exceeded')
    leader_radius=options.leader_width_px/2+.003
    def clear(points,request,frame):
        charge('checks',len(hard)+len(placements)*2)
        actual=_native(points);ink=LineString(actual).buffer((leader_radius+.002)/cos(pi/32),quad_segs=8)
        disk=Point(request.anchor).buffer(options.attachment_radius_px,quad_segs=32)
        for o,g in hard:
            # X-ray grid/section outlines are immutable geometry. Their
            # crossings cost score and remain explicit; their full ink still
            # forbids text. Glyphs, parameter text and other leaders are hard.
            if o.role in ('cell_edge','miller_section'):continue
            may_attach=o.role!='protected_text' and o.policy!='protected_text' and o.identity in request.attachment_ids
            probe=ink.difference(disk) if may_attach else ink
            if probe.intersects(g):return False
        for prior in placements:
            if ink.distance(box(*prior.frame))<options.clearance_px:return False
            if ink.intersects(LineString(prior.points).buffer(leader_radius*2+options.clearance_px)):return False
        # Own frame may meet at the endpoint, actual text begins inside a
        # deliberately larger protection frame. Stop one stroke radius outside.
        if ink.intersects(box(*frame)):return False
        return True
    def blocked(frame):
        charge('checks',len(hard)+len(placements)*2)
        g=box(*frame)
        if any(g.distance(o)<options.clearance_px for _,o in hard):return True
        return any(g.distance(box(*p.frame))<options.clearance_px or
            g.distance(LineString(p.points))<options.clearance_px+leader_radius for p in placements)
    # Stable scientific ordering: axis and section annotations, then sites
    # from upper to lower projected Y, then identity. No geometry moved.
    ordered=sorted(requests,key=lambda r:(0 if r.role in ('basis_axis_label','plane_label','defect_label') else 1,r.anchor[1],r.anchor[0],r.identity))
    if options.ordering=='sites':ordered=sorted(requests,key=lambda r:(r.role!='atom_label',r.anchor[1],r.anchor[0],r.identity))
    elif options.ordering=='reverse':ordered=list(reversed(ordered))
    elif options.ordering=='long_first':ordered=sorted(requests,key=lambda r:(-r.metrics.box_size[0],r.anchor[1],r.identity))
    for request in ordered:
        candidates=[]
        obstacle_regions=tuple((o.identity,_parts(o.polygons)) for o,_ in hard)
        for gap in options.gap_steps:
            for direction in options.directions:
                charge('candidates');charge('checks',len(hard))
                trial=layout_labels((LabelSpec(request.identity,request.identity,request.metrics,request.anchor,
                    preferred=(direction,),min_gap=gap,max_candidates=1),),obstacles=obstacle_regions,
                    canvas=options.canvas,label_clearance=options.clearance_px,max_candidates=1,max_shapes=500)
                if not trial.placements:continue
                frame=trial.placements[0].frame
                if blocked(frame):continue
                endpoint=(max(frame[0],min(request.anchor[0],frame[2])),max(frame[1],min(request.anchor[1],frame[3])))
                dx,dy=request.anchor[0]-endpoint[0],request.anchor[1]-endpoint[1];length=hypot(dx,dy)
                if length<1:continue
                end=(endpoint[0]+dx/length*(leader_radius+options.clearance_px),endpoint[1]+dy/length*(leader_radius+options.clearance_px))
                starts=[]
                for radius in (options.attachment_radius_px+options.clearance_px+leader_radius,):
                    start=(request.anchor[0]+(end[0]-request.anchor[0])/length*radius,request.anchor[1]+(end[1]-request.anchor[1])/length*radius)
                    starts.append(start)
                start=starts[0]
                for points in ((request.anchor,end),(request.anchor,(request.anchor[0],end[1]),end),
                        (request.anchor,(end[0],request.anchor[1]),end),(request.anchor,start,end),
                        (request.anchor,start,(start[0],end[1]),end),(request.anchor,start,(end[0],start[1]),end)):
                    points=tuple(p for i,p in enumerate(points) if not i or p!=points[i-1])
                    if not clear(points,request,frame):continue
                    bends=max(0,len(points)-2);distance=sum(hypot(b[0]-a[0],b[1]-a[1]) for a,b in zip(points,points[1:]))
                    line=LineString(points)
                    crossed=tuple(o.identity for o,g in hard if o.role in ('cell_edge','miller_section') and
                        line.difference(Point(request.anchor).buffer(options.attachment_radius_px)).intersects(g))
                    score=distance+12*bends+25*len(crossed)+options.directions.index(direction)*.1
                    candidates.append(AnnotationPlacement(request.identity,frame,direction,_native(points),request.attachment_ids,
                        options.attachment_radius_px,score,distance,bends,crossed));break
        if candidates:
            winner=min(candidates,key=lambda p:(p.score,p.direction,p.frame))
            # Reuse the public route engine for each already-clear free leg;
            # complete candidate ink above supplies the full obstacle check.
            for a,b in zip(winner.points,winner.points[1:]):
                charge('route_calls')
                batch=route_requests((RouteRequest(request.identity,request.identity,'text:'+request.identity,(a,),(b,)),),
                    obstacles=(),clearance=0,max_nodes=budget.max_route_nodes,max_visibility_edges=10,max_search_states=budget.max_search_states)
                charge('visibility_edges',batch.visibility_edges_examined)
                if not batch.routes:
                    if batch.stopped_by_budget:raise AnnotationBudgetError('selected leader leg exceeds route/search budget')
                    raise AnnotationError('validated candidate leg unexpectedly unroutable')
            placements.append(winner)
        else:unplaced.append((request.identity,'no_clear_text_and_full_leader_candidate',request.text))
    result=PreparedAnnotations(crystal,font,fixed,overrides,options,budget,obstacles,tuple(requests),tuple(placements),tuple(unplaced),tuple(fixed_metrics),tuple(sorted(counts.items())),options.ordering)
    if result.shape_count>budget.max_shapes or result.path_commands>budget.max_commands:raise AnnotationBudgetError('annotation output shape/command budget exceeded')
    return result


def export_curve_geometry(prepared):
    """Explicit scene composition payload, reusing the public curve adapter.

    This exports obstacle/protected-text source data; it registers nothing.
    Existing placed labels/leaders are emitted by this module to retain their
    source attachment contract, rather than reinterpreting source points.
    """
    if type(prepared) is not PreparedAnnotations or type(prepared.obstacles) is not tuple or len(prepared.obstacles)>128:
        raise AnnotationBudgetError('external curve export requires at most 128 immutable obstacles')
    if any(type(o) is not Obstacle for o in prepared.obstacles):raise AnnotationError('invalid external obstacle evidence')
    _validate_plan(prepared)
    return external_curve_geometry(canvas=list(prepared.options.canvas),obstacle_regions=tuple(
        ('obstacle'+str(i),o.identity,_parts(o.polygons)) for i,o in enumerate(prepared.obstacles) if o.policy=='protect_ink'),
        labels=[],routes=[])


def _text(canvas,name,runs,metrics,frame,color):
    from pptx.util import Pt
    from pptx.enum.text import MSO_ANCHOR,MSO_AUTO_SIZE
    from pptx.dml.color import RGBColor
    from pptx_primitives import el
    x,y,right,bottom=frame;shape=canvas.text(name,'',x,y,right-x,bottom-y,metrics.size,hex_color=color)
    tf=shape.text_frame;tf.word_wrap=False;tf.auto_size=MSO_AUTO_SIZE.NONE;tf.vertical_anchor=MSO_ANCHOR.TOP
    tf.margin_left=Pt((metrics.padding[0]-metrics.text_bounds[0])*.8);tf.margin_right=Pt(0)
    tf.margin_top=Pt((metrics.padding[1]-metrics.text_bounds[1])*.8);tf.margin_bottom=Pt(0)
    for line in range(len(metrics.line_advances)):
        paragraph=tf.paragraphs[0] if not line else tf.add_paragraph();paragraph.space_before=paragraph.space_after=Pt(0)
        paragraph.line_spacing=Pt(metrics.line_height*.8)
        for item in metrics.runs:
            if item.line!=line:continue
            bold,italic=_font_style(item.font.style)
            run=paragraph.add_run();run.text=item.text;run.font.name=item.font.family;run.font.size=Pt(item.size);run.font.color.rgb=RGBColor.from_string(color)
            run.font.bold=bold;run.font.italic=italic
            props=run._r.get_or_add_rPr()
            if item.baseline_shift:props.set('baseline',str(round(-item.baseline_shift/item.scale*100000)))
            props.append(el('ea',typeface=item.font.family));props.append(el('cs',typeface=item.font.family))
    return shape


def emit_reference_crystal(canvas,name,prepared):
    """A/B baseline: unchanged legacy crystal labels plus identical fixed text.

    Reference only; exposes known legacy label overlaps for the same source
    geometry/camera. It never claims the annotation layout's collision result.
    """
    _id(name);_validate_emission(canvas,prepared)
    tree=canvas.slide.shapes._spTree;old=tuple(tree)
    try:
        group=emit_crystal(canvas,name+' / geometry',prepared.crystal);shapes=[group]
        from edit_native import set_semantic_metadata
        for key,runs in prepared.overrides:
            request=next(r for r in prepared.requests if r.identity==key)
            source=next(p for p in prepared.crystal.primitives if p.role+':'+p.key==key)
            old_label=next(s for s in group.shapes if s.name.endswith('/ '+source.role+' '+source.key))
            x,y=source.box[:2];w,h=request.metrics.box_size
            updated=_text(canvas,old_label.name,runs,request.metrics,(x,y,x+w,y+h),request.color)
            set_semantic_metadata(updated,{'role':request.role,'crystal_key':request.source_key})
            group._element.replace(old_label._element,updated._element)
        for f,m in zip(prepared.fixed,prepared.fixed_metrics):
            background=canvas.rect(name+' / panel '+f.identity,f.frame[0],f.frame[1],f.frame[2]-f.frame[0],f.frame[3]-f.frame[1],f.background)
            text=_text(canvas,name+' / fixed '+f.identity,f.text,m,f.frame,f.color)
            for shape in (background,text):set_semantic_metadata(shape,{'role':'fixed_parameter_frame','annotation_source':f.identity})
            shapes.extend((background,text))
        return canvas.group(name,shapes)
    except Exception:
        for element in tuple(tree):
            if element not in old:tree.remove(element)
        for i,element in enumerate(old):
            if element.getparent() is not tree or tree.index(element)!=i:tree.insert(i,element)
        raise


def _validate_plan(prepared):
    """Native emitters/export share finite cost checks and full typed replay."""
    if type(prepared) is not PreparedAnnotations or type(prepared.placements) is not tuple:raise AnnotationError('requires exact immutable annotation plan')
    if type(prepared.budget) is not AnnotationBudget:raise AnnotationError('invalid prepared budget')
    AnnotationBudget(**asdict(prepared.budget))
    _canonical_crystal(prepared.crystal)
    for values,cap in ((prepared.placements,prepared.budget.max_labels),(prepared.requests,prepared.budget.max_labels),
            (prepared.obstacles,prepared.budget.max_obstacles),(prepared.fixed,16),(prepared.fixed_metrics,16),
            (prepared.overrides,prepared.budget.max_labels),(prepared.unplaced,prepared.budget.max_labels),(prepared.counters,10)):
        if type(values) is not tuple or len(values)>cap:raise AnnotationBudgetError('prepared evidence count exceeds finite cap')
    if any(type(p) is not AnnotationPlacement or type(p.points) is not tuple or len(p.points)>5 for p in prepared.placements):
        raise AnnotationError('invalid finite leader payload')
    if prepared.shape_count>prepared.budget.max_shapes or prepared.path_commands>prepared.budget.max_commands:raise AnnotationBudgetError('prepared output budget exceeded')
    expected=prepare_annotations(prepared.crystal,prepared.font,fixed=prepared.fixed,overrides=prepared.overrides,options=prepared.options,budget=prepared.budget)
    if not _same(prepared,expected):raise AnnotationError('annotation plan differs from complete deterministic replay')
    if prepared.unplaced:raise AnnotationError('unplaced scientific labels remain: '+','.join(p[0] for p in prepared.unplaced))


def _validate_emission(canvas,prepared):
    _validate_plan(prepared)
    actual=(canvas.presentation.slide_width/10160,canvas.presentation.slide_height/10160)
    if any(abs(a-b)>.0001 for a,b in zip(actual,prepared.options.canvas)):raise AnnotationError('Canvas extent differs from prepared page')


def emit_annotated_crystal(canvas,name,prepared):
    """Refuse tampered/incomplete plans, then replace ONLY task-created labels."""
    _id(name);_validate_emission(canvas,prepared)
    from edit_native import set_semantic_metadata
    tree=canvas.slide.shapes._spTree;old=tuple(tree)
    try:
        crystal=emit_crystal(canvas,name+' / geometry',prepared.crystal)
        for shape in tuple(crystal.shapes):
            if shape.has_text_frame and shape.text:crystal._element.remove(shape._element)
        source=prepared.crystal
        set_semantic_metadata(crystal,{'role':'crystal_geometry_without_legacy_text','protocol':'crystal_annotations_geometry_v1',
            'source_protocol':'crystal_geometry_v1','source_shape_count':source.shape_count,
            'shape_count':len(crystal.shapes)+1,'path_commands':source.path_commands,
            'direct_vectors':(source.lattice.a,source.lattice.b,source.lattice.c),'origin':source.lattice.origin,
            'unit':source.lattice.unit,'signed_volume':source.lattice.signed_volume,'reciprocal_two_pi':source.reciprocal_two_pi,
            'display':'unchanged_xray_geometry; text coordinated in parent group'})
        shapes=[crystal];requests={r.identity:r for r in prepared.requests}
        for f,m in zip(prepared.fixed,prepared.fixed_metrics):
            panel=canvas.rect(name+' / panel '+f.identity,f.frame[0],f.frame[1],f.frame[2]-f.frame[0],f.frame[3]-f.frame[1],f.background)
            text=_text(canvas,name+' / fixed '+f.identity,f.text,m,f.frame,f.color)
            for shape in (panel,text):set_semantic_metadata(shape,{'role':'fixed_parameter_frame','annotation_source':f.identity})
            shapes.extend((panel,text))
        for placement in prepared.placements:
            request=requests[placement.identity]
            leader=canvas.path(name+' / leader '+request.identity,(('M',*placement.points[0]),*(('L',*p) for p in placement.points[1:])),None,request.color,prepared.options.leader_width_px)
            text=_text(canvas,name+' / label '+request.identity,request.text,request.metrics,placement.frame,request.color)
            metadata={'annotation_source':request.identity,'crystal_role':request.role,'crystal_key':request.source_key,
                'scientific_anchor':request.anchor,'attachment_ids':placement.attachment_ids,'attachment_radius_px':placement.attachment_radius_px,
                'xray_crossings':placement.xray_crossings}
            set_semantic_metadata(leader,{'role':'scientific_leader',**metadata});set_semantic_metadata(text,{'role':'scientific_label',**metadata})
            shapes.extend((leader,text))
        root=canvas.group(name,shapes)
        set_semantic_metadata(root,{'role':'annotated_crystal','protocol':'crystal_annotations_v1','shape_count':prepared.shape_count,'path_commands':prepared.path_commands})
        return root
    except Exception:
        for element in tuple(tree):
            if element not in old:tree.remove(element)
        for index,element in enumerate(old):
            if element.getparent() is not tree or tree.index(element)!=index:tree.insert(index,element)
        raise
