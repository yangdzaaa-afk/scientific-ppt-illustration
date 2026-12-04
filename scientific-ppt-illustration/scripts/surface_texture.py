# SPDX-License-Identifier: MIT
"""Bounded UV *areas* on the opaque orthographic linear-frustum side chart.

Uses the existing SurfaceMap, shared native tube shader and polygon/native
preflight. No mesh unwrap, transparency visibility, displacement or live reflow.
Shapely is optional until preparation. See references/surface-texture.md.
"""
from dataclasses import asdict, dataclass
from hashlib import sha256
import json
from math import acos, atan2, cos, hypot, pi, radians, sin, sqrt
import re

from oblique_tube_surface import ObliqueTube, SharedTubeOptions, prepare_oblique_tube, emit_oblique_tube
from spatial_geometry import Camera
from surface_coordinates import SurfaceMap
from surface_shading import SurfaceStyle, number
from planar_geometry import PolygonRegion, intersection
from path_regions import prepare_native


class SurfaceTextureError(ValueError):
    pass


class SurfaceTextureBudgetError(SurfaceTextureError):
    pass


def _identity(value, label):
    if type(value) is not str or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.:/ -]{0,119}', value):
        raise SurfaceTextureError(label + ' requires a stable bounded ID')
    return value


def _ring(values):
    if type(values) not in (tuple, list) or not 3 <= len(values) <= 4096:
        raise SurfaceTextureError('UV rings require 3..4096 finite points')
    points = []
    for point in values:
        if type(point) not in (tuple, list) or len(point) != 2:
            raise SurfaceTextureError('UV point must have two coordinates')
        points.append((number(point[0], 'axial u', -.5, 1.5), number(point[1], 'periodic v', -1, 2)))
    if points[0] == points[-1] or any(a == b for a, b in zip(points, points[1:])):
        raise SurfaceTextureError('UV rings must be open with distinct consecutive vertices')
    return tuple(points)


@dataclass(frozen=True)
class UVMark:
    mark_id: str
    source_id: str
    outer: tuple
    holes: tuple = ()
    color: str = '253C4A'
    opacity: float = 22.

    def __post_init__(self):
        _identity(self.mark_id, 'mark_id'); _identity(self.source_id, 'source_id')
        if type(self.holes) not in (tuple, list) or len(self.holes) > 32:
            raise SurfaceTextureError('at most 32 finite holes per mark')
        outer = _ring(self.outer); holes = tuple(_ring(r) for r in self.holes)
        if len(outer) + sum(map(len, holes)) > 4096:
            raise SurfaceTextureBudgetError('mark input vertex cap exceeded')
        vs = [p[1] for ring in (outer, *holes) for p in ring]
        if max(vs) - min(vs) >= 1:
            raise SurfaceTextureError('one mark must span less than one periodic turn')
        if type(self.color) is not str or not re.fullmatch('[0-9A-F]{6}', self.color):
            raise SurfaceTextureError('color requires uppercase six-digit RGB')
        number(self.opacity, 'pigment opacity', 1, 35)
        object.__setattr__(self, 'outer', outer); object.__setattr__(self, 'holes', holes)


@dataclass(frozen=True)
class SurfaceTextureOptions:
    tolerance_px: float = .05
    quantization_px: float = .002
    min_feature_px: float = .04
    min_facing: float = .08
    axial_inset: float = .01
    max_coverage: float = .4

    def __post_init__(self):
        for key, low, high in (('tolerance_px', .0001, .25), ('quantization_px', .00001, .002),
                               ('min_feature_px', .001, 10), ('min_facing', .02, .5),
                               ('axial_inset', .001, .2), ('max_coverage', .001, .4)):
            number(getattr(self, key), key, low, high)


@dataclass(frozen=True)
class SurfaceTextureBudget:
    max_marks: int = 64
    max_input_vertices: int = 4096
    max_pieces: int = 128
    max_points: int = 12000
    max_commands: int = 13000
    max_subdivisions: int = 16000
    max_depth: int = 20
    max_shapes: int = 192
    max_stops: int = 1024

    def __post_init__(self):
        for key in self.__dataclass_fields__:
            value = getattr(self, key)
            if type(value) is not int or not 1 <= value <= getattr(type(self), key):
                raise SurfaceTextureBudgetError(key + ' must be positive and no larger than its hard cap')


@dataclass(frozen=True)
class TexturePiece:
    mark_id: str
    source_id: str
    turn_shift: int
    uv_polygons: tuple
    sampled_uv_polygons: tuple
    commands: tuple
    native_polygons: tuple
    color: str
    opacity: float
    geometric_error_bound_px: float
    quantization_displacement_px: float
    native_minimum_clearance_px: float
    source_surface_area: float
    sampled_screen_area: float
    native_screen_area: float
    jacobian_abs_range: tuple
    hole_count: int


@dataclass(frozen=True)
class PreparedSurfaceTexture:
    tube: ObliqueTube
    camera: Camera
    marks: tuple
    style: SurfaceStyle
    options: SurfaceTextureOptions
    budget: SurfaceTextureBudget
    body: object
    uv_domain: tuple
    pieces: tuple
    clipped_marks: tuple
    source_digest: str
    costs: tuple
    evidence: tuple

    def record(self):
        return {'protocol': 'opaque_frustum_uv_area_v1', 'source_digest': self.source_digest,
                'source': {'tube': asdict(self.tube), 'camera': asdict(self.camera),
                           'style': asdict(self.style), 'marks': [asdict(m) for m in self.marks]},
                'options': asdict(self.options), 'budget': asdict(self.budget),
                'uv_domain': self.uv_domain, 'clipped_marks': self.clipped_marks,
                'costs': dict(self.costs), 'evidence': dict(self.evidence),
                'pieces': [asdict(p) for p in self.pieces],
                'powerpoint': 'not run'}


def _edge_bound(tube, camera, a, b):
    """||d² projected F(a+s(b-a))/ds²|| / 8, 0<=s<=1.

    Orthographic projection has operator norm camera.scale. For linear r,
    the only second derivatives are r*theta'² and 2*r'*theta'.
    Linear interpolation error <= sup||F''||/8 also covers a return or cusp;
    this is not a midpoint sampling test. Floating arithmetic is separate.
    """
    dt = b[0]-a[0]; angle = 2*pi*(b[1]-a[1])
    radius = max(tube.radius(a[0]), tube.radius(b[0]))
    return camera.scale*(radius*angle*angle + 2*abs((tube.radius_end-tube.radius_start)*dt*angle))/8


def _preflight_visible(tube, camera, polygons):
    """Check the actual native polygon against the analytic opaque solid.

    At either end plane, invert the 2x2 projected disk basis. Along the screen
    ray the end-plane coordinates vary linearly with axial u; rho²-r(u)² is
    quadratic. A nonpositive minimum on [0,1] means membership in the projected
    convex solid. All polygon vertices inside therefore keep complete chords
    inside. The near cap is excluded separately: each native segment's minimum
    unit-ellipse radius is an exact quadratic minimization, plus a containment
    check for a cap wholly enclosed by the pigment shell. Near-zero double
    precision predicate values refuse instead of being snapped/relaxed.
    """
    from shapely.geometry import Point, Polygon
    az, el = radians(camera.azimuth), radians(camera.elevation)
    sa, ca, se, ce = sin(az), cos(az), sin(el), cos(el)
    if abs(sa*ce) <= .04:
        raise SurfaceTextureError('visible native preflight requires a finite oblique end face')
    centers = tuple(camera.project((tube.center[0]+tube.length*(u-.5),tube.center[1],tube.center[2]))[:2]
                    for u in (0.,1.))
    near = 1 if sa*ce > 0 else 0
    radii = tube.radius_start,tube.radius_end
    def disk_coordinates(p,end):
        dx,dy=((p[k]-centers[end][k])/camera.scale for k in (0,1))
        z=-dx/sa
        return (ca*se*z-dy)/ce,z
    def minimum(a,b,c):
        values=[c,a+b+c]
        if a>0 and 0 < -b/(2*a) < 1:
            s=-b/(2*a);values.append((a*s+b)*s+c)
        return min(values)
    for shell,holes in polygons:
        polygon=Polygon(shell,holes)
        if polygon.covers(Point(centers[near])):
            raise SurfaceTextureError('native pigment contains the excluded end-cap center')
        for ring in (shell,*holes):
            local=tuple(disk_coordinates(p,near) for p in ring)
            for p,a,b in zip(ring,local,local[1:]+local[:1]):
                q0,q1=disk_coordinates(p,0),disk_coordinates(p,1)
                d=tuple(y-x for x,y in zip(q0,q1));dr=radii[1]-radii[0]
                qa=sum(x*x for x in d)-dr*dr
                qb=2*(sum(x*y for x,y in zip(q0,d))-radii[0]*dr)
                qc=sum(x*x for x in q0)-radii[0]*radii[0]
                epsilon=1e-12*max(*(x*x for x in (*q0,*q1,*radii)),1e-24)
                if minimum(qa,qb,qc)>=-epsilon:
                    raise SurfaceTextureError('native pigment leaves or ambiguously touches the analytic visible silhouette')
                a=tuple(x/radii[near] for x in a);b=tuple(x/radii[near] for x in b)
                delta=tuple(y-x for x,y in zip(a,b))
                cap_min=minimum(sum(x*x for x in delta),2*sum(x*y for x,y in zip(a,delta)),sum(x*x for x in a))
                if cap_min<=1+1e-12:
                    raise SurfaceTextureError('native pigment intersects the excluded end-cap; refine tolerance or increase axial_inset')


def _preflight_native_cap(body, pigments):
    """Exclude the actual rounded native cubic cap as well as its ideal ellipse.

    Public native_frame predicts Canvas's exact control grid/EMU mapping.
    Existing bounded curve flattening gives a boundary allowance; the explicit
    miter outset contains its round distance neighborhood. This conservative
    internal checking contour is never emitted as a cover or a picture.
    """
    from native_color_field import native_frame
    from path_regions import fill_path
    from shapely.geometry import Polygon
    cap_layer=body.layers[-1]; commands=cap_layer.commands; frame=native_frame(commands)
    x,y,_,_=frame.control_box; ox,oy,w,h=frame.viewport; gw,gh=frame.grid_extent
    def point(a,b):return ox+round((a-x)*1000)*w/gw,oy+round((b-y)*1000)*h/gh
    native=tuple((row[0],*(v for i in range(1,len(row),2) for v in point(row[i],row[i+1]))) for row in commands)
    cap=fill_path(native,tolerance=.002)
    allowance=.00201+round(cap_layer.stroke_width*10160)/10160/2
    guarded=cap.as_polygon_region().to_geometry().buffer(allowance,join_style=2)
    for shell,holes in pigments:
        if Polygon(shell,holes).intersects(guarded):
            raise SurfaceTextureError('native pigment touches the actual native cap/stroke allowance; refine tolerance or increase axial_inset')
    return cap.vertex_count


def prepare_surface_texture(tube, camera, marks, *, style=SurfaceStyle(),
                            options=SurfaceTextureOptions(), budget=SurfaceTextureBudget()):
    """Clip unwrapped finite UV polygons, map both edges, preflight all output.

    u is normalized axial length; v is circumference turns at +Y seam. Each
    feature is one finite unwrapped polygon, optionally with holes. Copies by
    integer v are clipped into one continuous camera-front chart, so a visible
    periodic seam does not force an artificial split or double-paint.
    """
    if type(tube) is not ObliqueTube or type(camera) is not Camera or camera.projection != 'orthographic':
        raise SurfaceTextureError('exact ObliqueTube and orthographic Camera required')
    if type(style) is not SurfaceStyle or type(options) is not SurfaceTextureOptions or type(budget) is not SurfaceTextureBudget:
        raise SurfaceTextureError('exact style/options/budget records required')
    options = SurfaceTextureOptions(**asdict(options)); budget = SurfaceTextureBudget(**asdict(budget))
    mapping = SurfaceMap(tube, camera)
    tube, camera = mapping.geometry, mapping.camera
    style = SurfaceStyle(**asdict(style))
    if type(marks) not in (tuple, list) or len(marks) > budget.max_marks:
        raise SurfaceTextureBudgetError('marks require a finite tuple/list within max_marks')
    if any(type(m) is not UVMark for m in marks):
        raise SurfaceTextureError('marks require exact UVMark records')
    marks = tuple(UVMark(**asdict(m)) for m in marks)
    if len({m.mark_id for m in marks}) != len(marks):
        raise SurfaceTextureError('duplicate mark IDs')
    input_vertices = sum(len(m.outer)+sum(map(len, m.holes)) for m in marks)
    if input_vertices > budget.max_input_vertices:
        raise SurfaceTextureBudgetError('aggregate input vertex budget exceeded')
    # First optional backend access; import/record construction remains usable
    # in the Office interpreter. No buffer(0), make_valid or precision snapping.
    try:
        from shapely.geometry import Polygon, MultiPolygon
    except ImportError as error:
        raise SurfaceTextureError('surface texture preparation requires optional Shapely; use the verified geometry runtime') from error
    radial = hypot(*camera.view_direction[1:]); vx = camera.view_direction[0]
    ratio = (tube.slope*vx + options.min_facing*sqrt(1+tube.slope**2))/radial if radial else 2
    if not -1 < ratio < 1:
        raise SurfaceTextureError('no stable front chart at requested min_facing')
    mid = atan2(camera.view_direction[2], camera.view_direction[1]); half = acos(ratio)
    u0, u1 = options.axial_inset, 1-options.axial_inset
    v0, v1 = (mid-half)/(2*pi), (mid+half)/(2*pi)
    domain = PolygonRegion(((u0,v0),(u1,v0),(u1,v1),(u0,v1)), max_vertices=budget.max_points)
    pieces = []; absent = []; points = subdivisions = commands = 0
    worst_bound = 0.; all_native = []; clipped_input_vertices = 0

    def mapped_ring(ring):
        nonlocal points, subdivisions, worst_bound
        result = []
        for a, b in zip(ring, ring[1:]+ring[:1]):
            stack = [(a,b,0)]
            while stack:
                left,right,depth = stack.pop(); bound = _edge_bound(tube,camera,left,right)
                if bound > options.tolerance_px:
                    if depth >= budget.max_depth or subdivisions >= budget.max_subdivisions:
                        raise SurfaceTextureBudgetError('adaptive edge depth/subdivision budget cannot meet tolerance')
                    subdivisions += 1
                    middle = tuple((x+y)/2 for x,y in zip(left,right))
                    stack.extend(((middle,right,depth+1),(left,middle,depth+1)))
                else:
                    points += 1
                    if points > budget.max_points:
                        raise SurfaceTextureBudgetError('adaptive output point budget exceeded')
                    worst_bound = max(worst_bound,bound)
                    result.append(left)
        return tuple(result)

    for mark in marks:
        source = PolygonRegion(mark.outer, mark.holes, max_vertices=budget.max_input_vertices)
        found = False
        # source v in [-1,2], front interval in [-1,1]; these five shifts are
        # sufficient, finite, and declared. Non-area contacts explicitly refuse.
        for shift in (-2,-1,0,1,2):
            shifted = PolygonRegion(tuple((u,v+shift) for u,v in mark.outer),
                tuple(tuple((u,v+shift) for u,v in h) for h in mark.holes), max_vertices=budget.max_points)
            clipped = intersection(shifted, domain, max_vertices=budget.max_points)
            if clipped.is_empty:
                continue
            found = True
            clipped_input_vertices += clipped.vertex_count
            if clipped_input_vertices > budget.max_points:
                raise SurfaceTextureBudgetError('aggregate clipped UV vertex budget exceeded')
            if len(pieces) >= budget.max_pieces:
                raise SurfaceTextureBudgetError('clipped piece budget exceeded')
            sampled = tuple((mapped_ring(shell),tuple(mapped_ring(h) for h in holes)) for shell,holes in clipped.polygons)
            uv_lookup = {}; jacobians = []
            def project(ring):
                result = []
                for uv in ring:
                    s = mapping.evaluate(*uv,wrap=True)
                    det = abs(s.projected_du[0]*s.projected_dv[1]-s.projected_du[1]*s.projected_dv[0])
                    if s.projection_singular or s.facing != 'front':
                        raise SurfaceTextureError('clipped chart contains degenerate/back projection')
                    jacobians.append(det); result.append(s.projected); uv_lookup[s.projected] = uv
                return tuple(result)
            page = PolygonRegion.from_polygons(tuple((project(s),tuple(project(h) for h in hs)) for s,hs in sampled),
                                               max_vertices=budget.max_points)
            # Preserve exact command/UV correspondence after winding normalization.
            sampled = tuple((tuple(uv_lookup[p] for p in s),tuple(tuple(uv_lookup[p] for p in h) for h in hs))
                            for s,hs in page.polygons)
            native = prepare_native(page,min_feature=options.min_feature_px,max_path_commands=budget.max_commands)
            if native.max_vertex_displacement > options.quantization_px:
                raise SurfaceTextureError('native mapping exceeds quantization displacement allowance')
            _preflight_visible(tube,camera,native.quantized_polygons)
            commands += len(native.commands)
            if commands > budget.max_commands:
                raise SurfaceTextureBudgetError('aggregate texture command budget exceeded')
            geom = clipped.to_geometry(); rmean = tube.radius(geom.centroid.x)
            surface_area = geom.area*2*pi*tube.length*rmean*sqrt(1+tube.slope**2)
            all_native.extend(Polygon(s,h) for s,h in native.quantized_polygons)
            pieces.append(TexturePiece(mark.mark_id,mark.source_id,shift,clipped.polygons,sampled,native.commands,
                native.quantized_polygons,mark.color,mark.opacity,worst_bound,native.max_vertex_displacement,
                native.minimum_clearance,surface_area,native.area_before,native.area_after,
                (min(jacobians),max(jacobians)),clipped.hole_count))
        if not found: absent.append(mark.mark_id)
    if all_native:
        combined = MultiPolygon(all_native)
        if not combined.is_valid:
            raise SurfaceTextureError('marks overlap/touch after native mapping; declare disjoint pigment areas')
        if combined.minimum_clearance < options.min_feature_px:
            raise SurfaceTextureError('native inter-mark feature clearance below min_feature_px')
    # Exact projected *guarded* chart area, not a density count or a raster.
    screen_domain_area = camera.scale**2*tube.length*(u1-u0)*tube.radius(.5)*(
        radial*(sin(2*pi*v1-mid)-sin(2*pi*v0-mid))-tube.slope*vx*2*pi*(v1-v0))
    coverage = sum(p.native_screen_area for p in pieces)/screen_domain_area
    if coverage > options.max_coverage:
        raise SurfaceTextureBudgetError('native screen pigment coverage exceeds declared density budget')
    body = prepare_oblique_tube(tube,camera,style=style,color_mode='shared',
                                shared_options=SharedTubeOptions(geometry_mode='shared-grid-cover'))
    cap_check_points=_preflight_native_cap(body,tuple(part for piece in pieces for part in piece.native_polygons)) if pieces else 0
    total_shapes = len(body.layers)+1+len(pieces)+1  # body group + outer group
    total_commands = body.path_commands+commands
    stops = body.gradient_stops
    if total_shapes > budget.max_shapes or total_commands > budget.max_commands or stops > budget.max_stops:
        raise SurfaceTextureBudgetError('combined material/texture shapes, commands or stops exceed budget')
    digest = sha256(json.dumps((asdict(tube),asdict(camera),asdict(style),[asdict(m) for m in marks],asdict(options)),
                              sort_keys=True,allow_nan=False).encode()).hexdigest()
    costs = tuple(sorted(dict(input_marks=len(marks),input_vertices=input_vertices,clipped_uv_vertices=clipped_input_vertices,
        texture_pieces=len(pieces),sampled_points=points,subdivisions=subdivisions,texture_commands=commands,
        shapes=total_shapes,path_commands=total_commands,gradient_stops=stops,
        native_cap_check_points=cap_check_points,
        holes=sum(p.hole_count for p in pieces),fully_clipped_marks=len(absent)).items()))
    evidence = (('chart','ObliqueTube u=axial fraction; v=theta/(2*pi), +Y periodic seam'),
        ('visible_theta',body.theta_visible),('guarded_theta',(2*pi*v0,2*pi*v1)),
        ('geometric_error_bound_px',worst_bound),('quantization_displacement_px',max((p.quantization_displacement_px for p in pieces),default=0.)),
        ('guarded_screen_area_px2',screen_domain_area),('native_pigment_coverage',coverage),
        ('surface_area_unit','source model unit squared; not measured physical dimensions'),
        ('paint_order','shared material incl highlight -> <=35% pigment overlay; end face is outside texture chart'),
        ('highlight_scope','pigment modulates existing highlight by declared alpha; no optical or PBR calibration'),
        ('topology_scope','validated sampled and native polygons; interpolation bound alone is not a topology proof'),
        ('native_visibility','analytic convex body ray quadratics for vertices; complete native segment quadratics exclude near cap; ambiguous numerical predicates refuse'),
        ('native_cap_boundary_allowance_px',.00201),
        ('visibility_scope','single convex opaque linear frustum; guard/inset excludes silhouette and end rims'))
    return PreparedSurfaceTexture(tube,camera,marks,style,options,budget,body,(u0,u1,v0,v1),tuple(pieces),tuple(absent),digest,costs,evidence)


def emit_surface_texture(canvas, name, prepared):
    """Native editable body + pigment leaves, with deterministic replay/rollback."""
    _identity(name,'surface texture name')
    if type(prepared) is not PreparedSurfaceTexture:
        raise SurfaceTextureError('exact PreparedSurfaceTexture required')
    expected = prepare_surface_texture(prepared.tube,prepared.camera,prepared.marks,style=prepared.style,
                                       options=prepared.options,budget=prepared.budget)
    if prepared != expected:
        raise SurfaceTextureError('prepared surface texture differs from deterministic replay')
    from lxml import etree
    from edit_native import set_semantic_metadata
    tree = canvas.slide.shapes._spTree
    # Retain every existing node, not parsed copies: callers may hold handles
    # to leaves/properties inside nested groups. Restore their topology and
    # scalar XML state in place on failure, including failures after mutation.
    # OOXML classes override .text with aggregate/read-only accessors. Retain
    # raw XML text through the lxml descriptor, avoiding those content setters.
    xml_text = etree._Element.text
    snapshot = tuple((node,node.tag,tuple(node.attrib.items()),xml_text.__get__(node),node.tail,tuple(node))
                     for node in canvas.slide._element.iter())
    original_order = tuple(tree)
    try:
        shapes = [emit_oblique_tube(canvas,name+' / material',prepared.body)]
        for index,piece in enumerate(prepared.pieces):
            shape = canvas.path(f'{name} / texture:{piece.mark_id}:{index}',piece.commands,
                                (piece.color,piece.opacity),None,0)
            set_semantic_metadata(shape,{'role':'mapped-uv-pigment','source_id':piece.source_id,
                'mark_id':piece.mark_id,'turn_shift':piece.turn_shift,'source_digest':prepared.source_digest,
                'edit_cost_shapes':1,'path_commands':len(piece.commands),'holes':piece.hole_count})
            shapes.append(shape)
        group = canvas.group(name,shapes)
        set_semantic_metadata(group,{'role':'surface-texture','source_digest':prepared.source_digest,
                                     'protocol':'opaque_frustum_uv_area_v1','costs':dict(prepared.costs)})
        for node,tag,attributes,text,tail,children in snapshot:
            expected_children = original_order+(group._element,) if node is tree else children
            if (node.tag!=tag or tuple(node.attrib.items())!=attributes or xml_text.__get__(node)!=text or
                    node.tail!=tail or tuple(node)!=expected_children):
                raise SurfaceTextureError('surface texture emission changed existing slide XML or node topology')
        return group
    except Exception:
        # Detach all current children first, then reattach the exact original
        # nodes. This removes new output, recovers removed/moved descendants,
        # preserves element identity and restores both nesting and paint order.
        for node,tag,attributes,text,tail,children in snapshot:
            for child in tuple(node):node.remove(child)
            if node.tag!=tag:node.tag=tag
            node.attrib.clear();node.attrib.update(attributes)
            xml_text.__set__(node,text);node.tail=tail
        for node,tag,attributes,text,tail,children in snapshot:
            for child in children:node.append(child)
        raise
