# SPDX-License-Identifier: MIT
"""One native closed band/head over explicit C1 cubics and arc-length width.

Directions and source/target identities are authored inputs.  The width is a
cubic Bernstein function of normalized *shaft arc length*, not Bezier t.
Only the sampled polygon's topology is checked.  Error budgets do not certify
ideal-curve topology, PowerPoint pixels, or a physical transport interpretation.
"""
from dataclasses import asdict, dataclass, fields, is_dataclass
from math import acos, comb, fsum, hypot, isfinite

from curve_arrows import CubicSegment
from native_color_field import ColorRamp, compile_field, native_frame
from planar_geometry import PolygonRegion
from route_paths import NamedObstacle


def _number(value, label, low=-1e6, high=1e6):
    if type(value) not in (int, float) or not isfinite(value) or not low <= value <= high:
        raise ValueError(label+' must be finite bounded numeric, not bool')
    return float(value)


@dataclass(frozen=True)
class WidthProfile:
    controls: tuple = (4., 7., 13., 10.)

    def __post_init__(self):
        if type(self.controls) is not tuple or len(self.controls) != 4:
            raise ValueError('width requires exactly four immutable Bernstein controls')
        values = tuple(_number(v, 'width', .3, 80) for v in self.controls)
        object.__setattr__(self, 'controls', values)

    def at(self, u):
        u = _number(u, 'arc fraction', 0, 1)
        return fsum(comb(3, i)*(1-u)**(3-i)*u**i*v for i, v in enumerate(self.controls))


@dataclass(frozen=True)
class VariableArrowBudget:
    max_segments: int = 64
    max_samples: int = 512
    max_commands: int = 1100
    max_work: int = 50000
    max_depth: int = 18
    max_obstacles: int = 256

    def __post_init__(self):
        for key, low, high in (('max_segments', 1, 64), ('max_samples', 2, 512),
                ('max_commands', 8, 1100), ('max_work', 32, 50000),
                ('max_depth', 1, 18), ('max_obstacles', 0, 256)):
            value = getattr(self, key)
            if type(value) is not int or not low <= value <= high:
                raise ValueError(key+' outside lowerable finite cap')


@dataclass(frozen=True)
class VariableArrowSpec:
    route_id: str
    source_id: str
    target_id: str
    shaft: tuple
    source_direction: tuple
    target_direction: tuple
    width: WidthProfile = WidthProfile()
    head_length: float = 20.
    head_width: float = 25.
    tip: tuple | None = None
    clearance: float = 3.
    obstacles: tuple = ()
    ramp: ColorRamp = ColorRamp(((0., '287C8E'), (.5, '4EABAB'), (1., 'E1AC58')))
    paint_axis: tuple | None = None
    tolerance: float = .15
    arc_tolerance: float = .005
    min_feature: float = .002
    endpoint_angle_degrees: float = 8.
    budget: VariableArrowBudget = VariableArrowBudget()


@dataclass(frozen=True)
class PreparedVariableArrow:
    spec: VariableArrowSpec
    commands: tuple
    native_polygons: tuple
    centerline: tuple
    arc_samples: tuple
    widths: tuple
    tip: tuple
    bounds: tuple
    fill: object
    costs: tuple
    evidence: tuple
    clearances: tuple


def _point(value, label='point'):
    if type(value) is not tuple or len(value) != 2:
        raise ValueError(label+' must be an immutable 2D tuple')
    return tuple(_number(v, label) for v in value)


def _sub(a, b): return (a[0]-b[0], a[1]-b[1])
def _add(a, b): return (a[0]+b[0], a[1]+b[1])
def _mul(a, s): return (a[0]*s, a[1]*s)
def _dot(a, b): return a[0]*b[0]+a[1]*b[1]
def _cross(a, b): return a[0]*b[1]-a[1]*b[0]
def _length(a): return hypot(*a)


def _unit(a):
    a = _point(a, 'direction')
    length = _length(a)
    if length <= 1e-10: raise ValueError('nonzero direction required')
    return _mul(a, 1/length)


def _controls(curve): return curve.p0, curve.p1, curve.p2, curve.p3


def _split(curve):
    a, b, c, d = _controls(curve)
    ab, bc, cd = (_mul(_add(p, q), .5) for p, q in ((a, b), (b, c), (c, d)))
    abc, bcd = _mul(_add(ab, bc), .5), _mul(_add(bc, cd), .5)
    middle = _mul(_add(abc, bcd), .5)
    return CubicSegment(a, ab, abc, middle), CubicSegment(middle, bcd, cd, d)


def _geometry(curve):
    """Bernstein derivative-cone speed/curvature and control hull bounds.

    All derivative controls project positively on the endpoint chord. This
    restrictive sufficient test proves regularity for this cubic. Curvature's
    degree-3 cross-product controls bound its numerator; no sampled cusp test.
    Floating point evaluation is not outward-rounded interval arithmetic.
    """
    p = _controls(curve); chord = _sub(p[3], p[0]); low = _length(chord)
    if low <= 1e-9: raise ValueError('cubic endpoint chord collapses')
    axis = _mul(chord, 1/low)
    derivative = tuple(_mul(_sub(b, a), 3) for a, b in zip(p, p[1:]))
    speed = min(_dot(v, axis) for v in derivative)
    if speed <= 1e-8: raise ValueError('cubic fails positive derivative-cone regularity domain')
    second = tuple(_mul(_sub(b, a), 2) for a, b in zip(derivative, derivative[1:]))
    numerator = []
    for k in range(4):
        numerator.append(fsum(comb(2, i)*comb(1, j)/comb(3, k)*_cross(a, b)
            for i, a in enumerate(derivative) for j, b in enumerate(second) if i+j == k))
    curvature = max(abs(v) for v in numerator)/speed**3
    upper = fsum(_length(_sub(b, a)) for a, b in zip(p, p[1:]))
    # Distance to the endpoint segment, rather than its infinite supporting line.
    def distance(point):
        fraction = max(0., min(1., _dot(_sub(point, p[0]), chord)/(low*low)))
        return _length(_sub(point, _add(p[0], _mul(chord, fraction))))
    hull = max(distance(p[1]), distance(p[2]))
    return low, upper, curvature, hull, speed


def same(actual, expected):
    """Strict typed replay, including immutable topology/source containers."""
    if type(actual) is not type(expected): return False
    if type(expected) is PolygonRegion:
        return same(actual.polygons, expected.polygons) and actual.max_vertices == expected.max_vertices
    if is_dataclass(expected):
        return all(same(getattr(actual, f.name), getattr(expected, f.name)) for f in fields(expected))
    if type(expected) is tuple:
        return len(actual) == len(expected) and all(same(a, b) for a, b in zip(actual, expected))
    return actual == expected


def cubic_route(points, source_direction, target_direction, *, spans=3, handle_fraction=.4):
    """Finite arc-spaced Hermite approximation of an admitted polyline.

    This deliberately smooths the detour over whole spans, rather than only
    rounding each visibility vertex. It is not a clearance-preserving shortcut:
    callers MUST run complete band/head preparation on the returned cubics.
    Equal handles at joins give parametric C1; no C2 guarantee is made.
    """
    if type(points) is not tuple or not 2 <= len(points) <= 256:
        raise ValueError('bounded immutable route points required')
    points = tuple(_point(p) for p in points)
    if type(spans) is not int or not 1 <= spans <= 8: raise ValueError('route spans outside [1,8]')
    factor = _number(handle_fraction, 'handle fraction', .15, .45)
    lengths = tuple(_length(_sub(b, a)) for a, b in zip(points, points[1:]))
    if min(lengths) <= 1e-8: raise ValueError('duplicate route point')
    total = fsum(lengths); knots = [points[0]]
    for i in range(1, spans):
        wanted = total*i/spans; accumulated = 0.
        for a, b, distance in zip(points, points[1:], lengths):
            if accumulated+distance >= wanted:
                knots.append(_add(a, _mul(_sub(b, a), (wanted-accumulated)/distance))); break
            accumulated += distance
    knots.append(points[-1])
    directions = [_unit(source_direction)]
    directions.extend(_unit(_sub(knots[i+1], knots[i-1])) for i in range(1, spans))
    directions.append(_unit(target_direction))
    chord_lengths = tuple(_length(_sub(b, a)) for a, b in zip(knots, knots[1:]))
    handles = [chord_lengths[0]*factor]
    handles.extend(min(chord_lengths[i-1:i+1])*factor for i in range(1, spans))
    handles.append(chord_lengths[-1]*factor)
    return tuple(CubicSegment(a, _add(a, _mul(directions[i], handles[i])),
        _sub(b, _mul(directions[i+1], handles[i+1])), b) for i, (a, b) in enumerate(zip(knots, knots[1:])))


def prepare_variable_arrow(spec):
    """Build/quantize one whole closed band+head and check its entire ink.

    Arc length lies between summed chord/control polygon lengths. Width-u
    uncertainty, offset chord bound and final native displacement stay separate.
    The offset bound uses |delta normal| <= integral |curvature| ds, plus width
    Lipschitz and source Bezier control-hull bounds. Sufficient curvature-radius
    < .75 keeps both continuous flanks regular, including varying radius.
    """
    if type(spec) is not VariableArrowSpec: raise ValueError('exact VariableArrowSpec required')
    for identity in (spec.route_id, spec.source_id, spec.target_id):
        if type(identity) is not str or not identity.strip() or len(identity) > 256:
            raise ValueError('bounded explicit route/source/target identities required')
    if type(spec.budget) is not VariableArrowBudget: raise ValueError('exact budget required')
    budget = VariableArrowBudget(**asdict(spec.budget))
    if type(spec.width) is not WidthProfile: raise ValueError('exact width profile required')
    width = WidthProfile(spec.width.controls)
    if not same(width, spec.width): raise ValueError('width profile differs from canonical immutable source')
    if type(spec.shaft) is not tuple or not 1 <= len(spec.shaft) <= budget.max_segments:
        raise ValueError('immutable bounded cubic shaft required')
    for curve in spec.shaft:
        if type(curve) is not CubicSegment: raise ValueError('exact CubicSegment required')
        for p in _controls(curve): _point(p)
        _geometry(curve)
    for a, b in zip(spec.shaft, spec.shaft[1:]):
        # A fixed absolute vector tolerance hides an angle/speed jump when
        # endpoint derivatives are small. Compare the complete derivative
        # vectors on their own scale and compare their unit tangents too.
        # The common cubic derivative factor 3 cancels in both tests.
        da, db = _sub(a.p3, a.p2), _sub(b.p1, b.p0)
        la, lb = _length(da), _length(db)
        if (min(la, lb) == 0 or _length(_sub(a.p3, b.p0)) > 1e-9 or
                _length(_sub(da, db)) > 1e-10*max(la, lb) or
                _length(_sub(_mul(da, 1/la), _mul(db, 1/lb))) > 1e-10):
            raise ValueError('shaft joins must be parametric C1 with equal derivative vectors')
    tolerance = _number(spec.tolerance, 'offset tolerance', .01, 1.)
    arc_tolerance = _number(spec.arc_tolerance, 'arc tolerance', .00001, .1)
    clearance = _number(spec.clearance, 'clearance', 0, 100)
    feature = _number(spec.min_feature, 'min feature', .001, 1.)
    length = _number(spec.head_length, 'head length', 1., 200.)
    head_width = _number(spec.head_width, 'head width', .5, 200.)
    angle = _number(spec.endpoint_angle_degrees, 'endpoint angle', 0, 30)
    source, target = _unit(spec.source_direction), _unit(spec.target_direction)
    for actual, expected in ((_sub(spec.shaft[0].p1, spec.shaft[0].p0), source),
                              (_sub(spec.shaft[-1].p3, spec.shaft[-1].p2), target)):
        if acos(max(-1., min(1., _dot(_unit(actual), expected))))*180/3.141592653589793 > angle+1e-8:
            raise ValueError('cubic endpoint tangent disagrees with explicit direction')
    base = spec.shaft[-1].p3
    tip = _add(base, _mul(target, length)) if spec.tip is None else _point(spec.tip, 'tip')
    axis = _sub(tip, base)
    if (_length(axis) < length*.5 or _length(axis) > length*1.5 or
            acos(max(-1., min(1., _dot(_unit(axis), target))))*180/3.141592653589793 > angle+1e-8):
        raise ValueError('head tip disagrees with explicit length/direction')
    if head_width < width.controls[-1]*1.2: raise ValueError('head shoulders must exceed terminal shaft width by 20%')
    if type(spec.obstacles) is not tuple or len(spec.obstacles) > budget.max_obstacles:
        raise ValueError('immutable bounded named obstacles required')
    obstacle_ids = set(); obstacle_vertices = 0
    for obstacle in spec.obstacles:
        if type(obstacle) is not NamedObstacle or type(obstacle.region) is not PolygonRegion:
            raise ValueError('obstacles require exact NamedObstacle/PolygonRegion')
        if type(obstacle.source_id) is not str or not obstacle.source_id or obstacle.source_id in obstacle_ids:
            raise ValueError('unique explicit obstacle identity required')
        obstacle_ids.add(obstacle.source_id)
        if obstacle.region.is_empty: raise ValueError('empty obstacle is unsupported')
        obstacle_vertices += obstacle.region.vertex_count
        if obstacle_vertices > 20000: raise ValueError('aggregate obstacle vertex budget exceeded')
    if type(spec.ramp) is not ColorRamp: raise ValueError('exact RGB ramp required')
    ramp = ColorRamp(spec.ramp.knots)
    if not same(ramp, spec.ramp): raise ValueError('ramp differs from canonical immutable source')
    if len(ramp.knots) > 17: raise ValueError('arrow ramp limited to 17 shared source knots')
    work = 0
    def spend():
        nonlocal work
        work += 1
        if work > budget.max_work: raise ValueError('variable arrow work budget exhausted')
    leaves = []
    def subdivide(curve, index, t0, t1, depth, offset_check=None):
        spend(); low, high, curvature, hull, speed = _geometry(curve)
        if offset_check is not None:
            p = _controls(curve)
            for t in (0., .5, 1.):
                d = tuple(3*((1-t)**2*(p[1][i]-p[0][i])+2*(1-t)*t*(p[2][i]-p[1][i])+t*t*(p[3][i]-p[2][i])) for i in (0, 1))
                dd = tuple(6*((1-t)*(p[2][i]-2*p[1][i]+p[0][i])+t*(p[3][i]-2*p[2][i]+p[1][i])) for i in (0, 1))
                if max(width.controls)*abs(_cross(d, dd))/(2*_length(d)**3) >= .75:
                    raise ValueError('offset cusp safety margin violated')
        arc_ok = high-low <= arc_tolerance*(t1-t0)/len(spec.shaft)
        offset_ok = True if offset_check is None else offset_check(low, high, curvature, hull)
        if arc_ok and offset_ok:
            if len(leaves)+1 >= budget.max_samples: raise ValueError('variable arrow sample budget exhausted')
            leaves.append((index, t0, t1, curve, low, high, curvature, hull, depth))
            return
        if depth >= budget.max_depth:
            raise ValueError('variable arrow subdivision depth exhausted; segment='+str(index)+
                ', arc_gap='+str(high-low)+', radius_curvature='+str(max(width.controls)*curvature/2))
        left, right = _split(curve); middle = (t0+t1)/2
        subdivide(left, index, t0, middle, depth+1, offset_check)
        subdivide(right, index, middle, t1, depth+1, offset_check)
    for i, curve in enumerate(spec.shaft): subdivide(curve, i, 0., 1., 0)
    lower, upper = fsum(row[4] for row in leaves), fsum(row[5] for row in leaves)
    if lower < 2*length or upper > 20000: raise ValueError('shaft length outside head/length domain')
    u_error = (upper-lower)/lower
    radius = max(width.controls)/2
    radius_lipschitz = 1.5*max(abs(b-a) for a, b in zip(width.controls, width.controls[1:]))
    def offset_error(low, high, curvature, hull):
        return hull+radius*curvature*high+radius_lipschitz*(high/lower+u_error)
    def accepted(low, high, curvature, hull):
        return radius*curvature < .75 and offset_error(low, high, curvature, hull) <= tolerance
    original = leaves; leaves = []
    for row in original: subdivide(row[3], row[0], row[1], row[2], row[8], accepted)
    lower, upper = fsum(row[4] for row in leaves), fsum(row[5] for row in leaves)
    estimate = (lower+upper)/2
    distances = [0.]; points = [leaves[0][3].p0]; normals = []
    start_direction = _unit(_sub(leaves[0][3].p1, points[0]))
    normals.append((-start_direction[1], start_direction[0]))
    for row in leaves:
        distances.append(distances[-1]+(row[4]+row[5])/2); points.append(row[3].p3)
        tangent = _unit(_sub(row[3].p3, row[3].p2)); normals.append((-tangent[1], tangent[0]))
    fractions = tuple(min(1., max(0., s/estimate)) for s in distances)
    widths = tuple(width.at(u) for u in fractions)
    left = tuple(_add(p, _mul(n, w/2)) for p, n, w in zip(points, normals, widths))
    right = tuple(_sub(p, _mul(n, w/2)) for p, n, w in zip(points, normals, widths))
    normal = (-target[1], target[0])
    shoulder_left, shoulder_right = _add(base, _mul(normal, head_width/2)), _sub(base, _mul(normal, head_width/2))
    outline = (*left, shoulder_left, tip, shoulder_right, *reversed(right))
    from shapely.geometry import LineString, Polygon
    if not LineString(points).is_simple: raise ValueError('shaft self-intersects')
    polygon = Polygon(outline)
    if not polygon.is_valid or polygon.area <= 0 or not polygon.boundary.is_simple:
        raise ValueError('complete band/head self-intersects or degenerates')
    from path_regions import prepare_native
    region = PolygonRegion.from_geometry(polygon, max_vertices=budget.max_commands)
    native = prepare_native(region, min_feature=feature, max_path_commands=budget.max_commands)
    frame = native_frame(native.commands)
    actual = PolygonRegion.from_polygons(native.quantized_polygons, max_vertices=budget.max_commands).to_geometry()
    error = max(offset_error(row[4], row[5], row[6], row[7]) for row in leaves)
    clearances = []
    for obstacle in spec.obstacles:
        spend(); geometry = obstacle.region.to_geometry()
        gap = actual.distance(geometry)-error-native.max_vertex_displacement
        clearances.append((obstacle.source_id, gap))
        if actual.intersects(geometry) or gap+1e-9 < clearance:
            raise ValueError('whole band/head violates clearance to '+obstacle.source_id)
    if spec.paint_axis is None:
        a, b = points[0], tip
    else:
        if type(spec.paint_axis) is not tuple or len(spec.paint_axis) != 2: raise ValueError('paint axis requires two immutable points')
        a, b = (_point(v, 'paint axis') for v in spec.paint_axis)
    delta = _sub(b, a); square = _dot(delta, delta)
    if square < 1e-6: raise ValueError('paint axis collapses')
    field = (delta[0]/square, delta[1]/square, -_dot(delta, a)/square)
    fill = compile_field(field, ramp, frame)
    samples = tuple((row[0], row[1], row[2]) for row in leaves)
    turn = fsum(acos(max(-1., min(1., _dot(normals[i], normals[i+1])))) for i in range(len(normals)-1))
    return PreparedVariableArrow(spec, native.commands, native.quantized_polygons, tuple(points),
        tuple(zip(fractions, samples+((leaves[-1][0], 1., 1.),))), widths, tip, native.bounds, fill,
        (('native_shapes', 1), ('path_commands', len(native.commands)), ('gradient_stops', len(fill.stops)),
         ('samples', len(points)), ('work', work)),
        (('shaft_length_interval', (lower, upper)), ('arc_fraction_error_bound', (upper-lower)/lower),
         ('offset_chord_error_bound_px', error), ('native_vertex_displacement_px', native.max_vertex_displacement),
         ('max_radius_curvature_bound', max(radius*row[6] for row in leaves)),
         ('total_turn_measured_radians', turn), ('width_parameter', 'normalized-shaft-arc-length'),
         ('paint_parameter', 'one-page-affine-field'), ('ideal_topology_certified', False),
         ('rendered_color_error_bound', None)), tuple(clearances))


class SlideAppendTransaction:
    """Restore original node identities/descendants/order, and verify success.

    Scope is this slide XML. File publication, relationships and arbitrary
    external Canvas effects are not covered by this transaction.
    """
    def __init__(self, canvas):
        from lxml import etree
        self.tree = canvas.slide.shapes._spTree
        self.raw_text = etree._Element.text
        self.snapshot = tuple((n, n.tag, tuple(n.attrib.items()), self.raw_text.__get__(n), n.tail, tuple(n))
                              for n in canvas.slide._element.iter())
        self.original = tuple(self.tree)

    def verify(self, additions):
        for node, tag, attrib, text, tail, children in self.snapshot:
            if (node.tag != tag or tuple(node.attrib.items()) != attrib or
                    self.raw_text.__get__(node) != text or node.tail != tail or
                    (node is not self.tree and tuple(node) != children)):
                raise ValueError('variable arrow emission modified existing slide nodes')
        if tuple(self.tree) != self.original+tuple(additions):
            raise ValueError('variable arrow emission changed existing paint order/ownership')

    def restore(self):
        for node, tag, attrib, text, tail, children in self.snapshot:
            for child in tuple(node): node.remove(child)
            node.tag = tag; node.attrib.clear(); node.attrib.update(attrib)
            self.raw_text.__set__(node, text); node.tail = tail
        for node, tag, attrib, text, tail, children in self.snapshot:
            for child in children: node.append(child)


def emit_variable_arrow(canvas, prepared, *, name):
    """Validate complete replay before Canvas; emit one editable filled path."""
    from pptx_primitives import Canvas, gradient
    from edit_native import set_semantic_metadata
    if not isinstance(canvas, Canvas) or type(prepared) is not PreparedVariableArrow:
        raise ValueError('Canvas/PreparedVariableArrow required')
    if type(name) is not str or not name.strip() or len(name) > 256:
        raise ValueError('bounded nonempty native name required')
    if any(s.name == name for s in canvas.slide.shapes): raise ValueError('native arrow name already exists')
    expected = prepare_variable_arrow(prepared.spec)
    if not same(prepared, expected): raise ValueError('variable arrow differs from deterministic complete source replay')
    transaction = SlideAppendTransaction(canvas)
    try:
        shape = canvas.path(name, prepared.commands,
            gradient(prepared.fill.drawing_stops(), prepared.fill.angle), None, 0)
        set_semantic_metadata(shape, {'id': name, 'role': 'variable-band-head',
            'route_id': prepared.spec.route_id, 'source_id': prepared.spec.source_id,
            'target_id': prepared.spec.target_id, 'width_parameter': 'normalized-shaft-arc-length',
            'gradient_policy': 'native-uncalibrated-affine', 'costs': dict(prepared.costs)})
        transaction.verify((shape._element,))
        return shape
    except Exception:
        transaction.restore()
        raise
