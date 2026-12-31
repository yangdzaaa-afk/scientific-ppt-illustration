# SPDX-License-Identifier: MIT
"""Bounded C1 cubic scientific arrows over explicit visibility routes.

The visibility router remains the owner of obstacle-aware polyline routing.
This module only turns an already placed RouteResult into a smooth native
DrawingML shaft and an explicit filled arrowhead after rechecking their full
visible footprints against the caller's original obstacle regions.
"""
from dataclasses import dataclass
from itertools import islice
from math import fsum, hypot, isfinite

from route_paths import NamedObstacle, RouteResult


@dataclass(frozen=True)
class ArrowPort:
    """A caller-declared route endpoint and its scientific direction."""
    point: tuple
    direction: tuple
    obstacle_id: str | None = None


@dataclass(frozen=True)
class CubicSegment:
    p0: tuple
    p1: tuple
    p2: tuple
    p3: tuple


@dataclass(frozen=True)
class CurveArrowSpec:
    route: RouteResult
    source_port: ArrowPort
    target_port: ArrowPort
    obstacles: tuple = ()
    width: float = 1.5
    head_length: float = 8.0
    head_width: float = 7.0
    clearance: float = 1.0
    smoothing: float = 2.0
    curve_tolerance: float = 0.025
    ink: str = "26384A"
    endpoint_angle_tolerance_degrees: float = 8.0
    max_route_points: int = 128
    max_curve_segments: int = 256
    max_samples: int = 20000
    max_evaluations: int = 200000
    max_commands: int = 2000
    max_shapes: int = 2
    max_depth: int = 18
    forbidden_routes: tuple = ()
    directed: bool = True


@dataclass(frozen=True)
class PreparedCurveArrow:
    spec: CurveArrowSpec
    route_id: str
    source_id: str
    target_id: str
    shaft: tuple
    centerline_samples: tuple
    head_tip: tuple
    head_base: tuple
    head_polygon: tuple
    width: float
    clearance: float
    curve_error_bound: float
    native_quantization_bound: float
    obstacle_clearances: tuple
    route_clearances: tuple
    costs: tuple
    ink: str


def _number(value, name, *, minimum=0.0, strict=False):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value):
        raise ValueError(f"{name} must be finite")
    value = float(value)
    if (value <= minimum if strict else value < minimum):
        op = ">" if strict else ">="
        raise ValueError(f"{name} must be {op} {minimum}")
    return value


def _point(value, name):
    if not isinstance(value, (tuple, list)) or len(value) != 2:
        raise ValueError(f"{name} must be a 2D point")
    return (_number(value[0], name, minimum=float("-inf")),
            _number(value[1], name, minimum=float("-inf")))


def _unit(value, name):
    point = _point(value, name)
    length = hypot(*point)
    if length < 1e-10:
        raise ValueError(f"{name} must have nonzero length")
    return (point[0] / length, point[1] / length)


def _sub(a, b):
    return (a[0] - b[0], a[1] - b[1])


def _add(a, b):
    return (a[0] + b[0], a[1] + b[1])


def _mul(a, scalar):
    return (a[0] * scalar, a[1] * scalar)


def _distance(a, b):
    return hypot(a[0] - b[0], a[1] - b[1])


def _same(a, b, tolerance=1e-7):
    return _distance(a, b) <= tolerance


def _segment_distance(point, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    denominator = dx * dx + dy * dy
    if denominator <= 1e-20:
        return _distance(point, a)
    t = max(0.0, min(1.0, ((point[0] - a[0]) * dx + (point[1] - a[1]) * dy) / denominator))
    return _distance(point, (a[0] + t * dx, a[1] + t * dy))


def _cubic_point(segment, t):
    u = 1.0 - t
    return tuple(u**3 * segment.p0[i] + 3 * u*u*t * segment.p1[i] +
                 3 * u*t*t * segment.p2[i] + t**3 * segment.p3[i] for i in (0, 1))


def _split_cubic(segment, t):
    a = _add(segment.p0, _mul(_sub(segment.p1, segment.p0), t))
    b = _add(segment.p1, _mul(_sub(segment.p2, segment.p1), t))
    c = _add(segment.p2, _mul(_sub(segment.p3, segment.p2), t))
    d = _add(a, _mul(_sub(b, a), t))
    e = _add(b, _mul(_sub(c, b), t))
    f = _add(d, _mul(_sub(e, d), t))
    return CubicSegment(segment.p0, a, d, f), CubicSegment(f, e, c, segment.p3)


class _Work:
    def __init__(self, maximum):
        self.maximum = maximum
        self.count = 0

    def spend(self, count=1):
        self.count += count
        if self.count > self.maximum:
            raise ValueError("curve arrow evaluation budget exhausted")


def _arc_length(segment, end_t, work, samples=32):
    if end_t <= 0:
        return 0.0
    previous = segment.p0
    total = 0.0
    for index in range(1, samples + 1):
        work.spend()
        point = _cubic_point(segment, end_t * index / samples)
        total += _distance(previous, point)
        previous = point
    return total


def _flatten(segment, tolerance, max_depth, work, sample_budget, output):
    """Conservative chord flattening; control hull is within reported error."""
    stack = [(segment, 0)]
    local_error = 0.0
    while stack:
        current, depth = stack.pop()
        work.spend()
        error = max(_segment_distance(current.p1, current.p0, current.p3),
                    _segment_distance(current.p2, current.p0, current.p3))
        if error <= tolerance:
            needs_start = not output or not _same(output[-1], current.p0, 1e-8)
            needed = 1 + int(needs_start)
            if len(output) + needed > sample_budget:
                raise ValueError("curve arrow sample budget exhausted")
            if not output:
                output.append(current.p0)
            elif needs_start:
                output.append(current.p0)
            output.append(current.p3)
            local_error = max(local_error, error)
            continue
        if depth >= max_depth:
            raise ValueError("curve arrow subdivision depth cannot meet tolerance")
        left, right = _split_cubic(current, 0.5)
        stack.append((right, depth + 1))
        stack.append((left, depth + 1))
    return local_error


def _route_geometry(route):
    if not isinstance(route, RouteResult) or route.status != "placed":
        raise ValueError("curve arrows require a placed RouteResult")
    if route.crossings:
        raise ValueError("RouteResult reports unresolved crossings")
    if len(route.points) < 2:
        raise ValueError("RouteResult needs at least two points")
    points = tuple(_point(value, "route point") for value in route.points)
    if any(_distance(a, b) <= 1e-8 for a, b in zip(points, points[1:])):
        raise ValueError("RouteResult contains a zero-length segment")
    measured_length = fsum(_distance(a, b) for a, b in zip(points, points[1:]))
    reported_length = _number(route.length, "RouteResult length")
    if abs(measured_length - reported_length) > max(1e-7, measured_length * 1e-9):
        raise ValueError("RouteResult length does not match its serialized points")
    terminal = None
    if route.terminal_segment is not None:
        if len(route.terminal_segment) != 2:
            raise ValueError("RouteResult terminal segment must have two points")
        terminal = tuple(_point(value, "terminal segment point") for value in route.terminal_segment)
        if not _same(terminal[0], points[-1]):
            raise ValueError("terminal segment must start at the RouteResult endpoint")
        if _distance(*terminal) <= 1e-8:
            raise ValueError("terminal segment must have positive length")
    return points, terminal


def _normalised_obstacles(values):
    result = []
    seen = set()
    try:
        iterator = iter(values)
    except TypeError as error:
        raise ValueError("curve arrow obstacles must be iterable") from error
    for index, value in enumerate(islice(iterator, 501)):
        if index >= 500:
            raise ValueError("curve arrow obstacle budget exceeded")
        if isinstance(value, NamedObstacle):
            source_id, region = value.source_id, value.region
        elif isinstance(value, (tuple, list)) and len(value) == 2:
            source_id, region = value
        else:
            raise ValueError("curve arrows require explicit (source_id, PolygonRegion) obstacles")
        if not isinstance(source_id, str) or not source_id or source_id in seen:
            raise ValueError("obstacle IDs must be nonempty and unique")
        seen.add(source_id)
        if hasattr(region, "as_polygon_region"):
            region = region.as_polygon_region()
        from planar_geometry import PolygonRegion
        if not isinstance(region, PolygonRegion):
            raise ValueError("arrow obstacles must preserve PolygonRegion outlines")
        geometry = region.to_geometry()
        if geometry.is_empty or not geometry.is_valid:
            raise ValueError(f"obstacle {source_id} is empty or invalid")
        result.append((source_id, region, geometry))
    return tuple(result)


def _curve_segments(points, source_direction, target_direction, smoothing, terminal_length=0.0):
    incoming = [_unit(_sub(b, a), "route tangent") for a, b in zip(points, points[1:])]
    tangents = [source_direction]
    for before, after in zip(incoming, incoming[1:]):
        summed = (before[0] + after[0], before[1] + after[1])
        if hypot(*summed) < 1e-6:
            raise ValueError("route contains a reversal that cannot be C1 smoothed")
        tangents.append(_unit(summed, "corner tangent"))
    tangents.append(target_direction)
    lengths = [_distance(a, b) for a, b in zip(points, points[1:])]
    if terminal_length > 0:
        lengths.append(terminal_length)
    handles = []
    for index in range(len(points)):
        adjacent = []
        if index > 0:
            adjacent.append(lengths[index - 1])
        if index < len(lengths):
            adjacent.append(lengths[index])
        handles.append(min(smoothing, 0.45 * min(adjacent)))
    if any(value <= 1e-8 for value in handles):
        raise ValueError("route has insufficient length for a nondegenerate C1 handle")
    curves = []
    for index, (start, end) in enumerate(zip(points, points[1:])):
        curves.append(CubicSegment(start, _add(start, _mul(tangents[index], handles[index])),
                                   _sub(end, _mul(tangents[index + 1], handles[index + 1])), end))
    return curves, handles[-1]


def _trim_tail(curves, trim, work):
    lengths = [_arc_length(curve, 1.0, work) for curve in curves]
    total = sum(lengths)
    if trim >= total - 1e-7:
        raise ValueError("arrowhead is longer than the available route")
    keep = len(curves)
    remaining = trim
    while keep and remaining >= lengths[keep - 1] - 1e-8:
        remaining -= lengths[keep - 1]
        keep -= 1
    if remaining <= 1e-8:
        return tuple(curves[:keep])
    index = keep - 1
    if index < 0:
        raise ValueError("arrowhead consumes the whole shaft")
    curve = curves[index]
    # Solve for the retained prefix length with a bounded, deterministic search.
    wanted = lengths[index] - remaining
    low, high = 0.0, 1.0
    for _ in range(32):
        middle = (low + high) / 2
        if _arc_length(curve, middle, work) < wanted:
            low = middle
        else:
            high = middle
    prefix, _ = _split_cubic(curve, (low + high) / 2)
    return tuple((*curves[:index], prefix))


def _match_split_join(curves):
    """Restore parametric C1 speed where arc-length trimming shortened a cubic."""
    if len(curves) < 2:
        return curves
    left, right = curves[-2:]
    right_derivative = _sub(right.p1, right.p0)
    left_derivative = _sub(left.p3, left.p2)
    left_size, right_size = hypot(*left_derivative), hypot(*right_derivative)
    if min(left_size, right_size) <= 1e-10:
        raise ValueError("arrowhead trim creates a zero C1 join derivative")
    cosine = ((left_derivative[0] * right_derivative[0] +
               left_derivative[1] * right_derivative[1]) / (left_size * right_size))
    if cosine < 1 - 1e-8:
        raise ValueError("trimmed route cannot preserve C1 tangent direction")
    # Splitting a Bezier changes its parameter speed at the new endpoint. Move
    # only the preceding segment's end control so both derivatives are equal;
    # the changed curve then passes through the same obstacle oracle as all
    # other smooth geometry.
    adjusted = CubicSegment(left.p0, left.p1, _sub(left.p3, right_derivative), left.p3)
    return tuple((*curves[:-2], adjusted, right))


def _arrowhead(tip, direction, length, width, *, base_center=None):
    base = _sub(tip, _mul(direction, length)) if base_center is None else base_center
    normal = (-direction[1], direction[0])
    left = _add(base, _mul(normal, width / 2))
    right = _sub(base, _mul(normal, width / 2))
    return base, (tip, left, right)


def prepare_curve_arrow(spec: CurveArrowSpec) -> PreparedCurveArrow:
    """Fit and validate one C1 arrow. It never returns the original polyline.

    Obstacle clearance is measured from the original PolygonRegion geometry to
    the complete shaft stroke outline or filled arrowhead. The curve flattening
    bound and a conservative native-coordinate quantization allowance are
    subtracted before the contract clearance is accepted.
    """
    if not isinstance(spec, CurveArrowSpec):
        raise ValueError("prepare_curve_arrow requires CurveArrowSpec")
    if type(spec.directed) is not bool:
        raise ValueError("directed must be a boolean")
    bounds = (("width", spec.width, 0, True), ("head_length", spec.head_length, 0, True),
              ("head_width", spec.head_width, 0, True), ("clearance", spec.clearance, 0, False),
              ("smoothing", spec.smoothing, 0, True), ("curve_tolerance", spec.curve_tolerance, 0, True),
              ("endpoint_angle_tolerance_degrees", spec.endpoint_angle_tolerance_degrees, 0, False))
    values = {name: _number(value, name, minimum=minimum, strict=strict)
              for name, value, minimum, strict in bounds}
    for name, value, minimum, maximum in (
            ("max_route_points", spec.max_route_points, 2, 256),
            ("max_curve_segments", spec.max_curve_segments, 1, 512),
            ("max_samples", spec.max_samples, 2, 100000),
            ("max_evaluations", spec.max_evaluations, 32, 1000000),
            ("max_commands", spec.max_commands, 7, 10000),
            ("max_shapes", spec.max_shapes, 2, 2),
            ("max_depth", spec.max_depth, 1, 24)):
        if isinstance(value, bool) or not isinstance(value, int) or not minimum <= value <= maximum:
            raise ValueError(f"{name} is outside its bounded range")
    if values["endpoint_angle_tolerance_degrees"] > 30:
        raise ValueError("endpoint angle tolerance cannot exceed 30 degrees")
    if not isinstance(spec.ink, str) or len(spec.ink.removeprefix("#")) != 6:
        raise ValueError("ink must be a six-digit RGB color")
    try:
        int(spec.ink.removeprefix("#"), 16)
    except ValueError as error:
        raise ValueError("ink must be a six-digit RGB color") from error
    if not isinstance(spec.source_port, ArrowPort) or not isinstance(spec.target_port, ArrowPort):
        raise ValueError("source and target ports must be explicit ArrowPort values")
    if spec.source_port.obstacle_id is not None:
        raise ValueError("source-port obstacle exemptions are unsupported; declare free-space source geometry")

    points, terminal = _route_geometry(spec.route)
    if not all(isinstance(value, str) and value for value in
               (spec.route.route_id, spec.route.source_id, spec.route.target_id)):
        raise ValueError("RouteResult must preserve nonempty route/source/target IDs")
    if len(points) > spec.max_route_points:
        raise ValueError("route point budget exceeded")
    source_point = _point(spec.source_port.point, "source port")
    target_point = _point(spec.target_port.point, "target port")
    source_direction = _unit(spec.source_port.direction, "source direction")
    target_direction = _unit(spec.target_port.direction, "target direction")
    tip = terminal[1] if terminal is not None else points[-1]
    if not _same(source_point, points[0]) or not _same(target_point, tip):
        raise ValueError("explicit port points must match the RouteResult endpoints")
    angle_limit = values["endpoint_angle_tolerance_degrees"] * 3.141592653589793 / 180
    import math
    if math.acos(max(-1.0, min(1.0, _unit(_sub(points[1], points[0]), "source segment")[0] * source_direction[0] +
                                           _unit(_sub(points[1], points[0]), "source segment")[1] * source_direction[1]))) > angle_limit:
        raise ValueError("source port tangent disagrees with the RouteResult first segment")
    target_segment = _sub(terminal[1], terminal[0]) if terminal is not None else _sub(points[-1], points[-2])
    target_segment = _unit(target_segment, "target segment")
    if math.acos(max(-1.0, min(1.0, target_segment[0] * target_direction[0] + target_segment[1] * target_direction[1]))) > angle_limit:
        raise ValueError("target port direction disagrees with the RouteResult terminal")
    if not spec.directed and terminal is not None:
        raise ValueError("undirected links cannot claim an arrowhead terminal exemption")
    if terminal is not None and (not spec.target_port.obstacle_id or
                                 spec.route.terminal_exempt_obstacle != spec.target_port.obstacle_id):
        raise ValueError("terminal segment exemption must match the declared target obstacle")
    if spec.target_port.obstacle_id is not None and terminal is None:
        # The exemption is still explicit, but the route itself must not claim an
        # unverified terminal passage into that object.
        raise ValueError("an obstacle target requires RouteResult terminal-segment evidence")

    try:
        from shapely.geometry import LineString, Point, Polygon
    except ImportError as error:
        raise ImportError("smooth curve arrows require optional Shapely; use the geometry runtime") from error
    obstacles = _normalised_obstacles(spec.obstacles)
    obstacle_by_id = {source_id: geometry for source_id, _, geometry in obstacles}
    if spec.target_port.obstacle_id is not None:
        target_geometry = obstacle_by_id.get(spec.target_port.obstacle_id)
        if target_geometry is None or not target_geometry.covers(Point(tip)):
            raise ValueError("declared target tip must be covered by its named obstacle")

    terminal_length = _distance(*terminal) if terminal is not None else 0.0
    curves, terminal_handle = _curve_segments(points, source_direction, target_direction,
                                               values["smoothing"], terminal_length)
    if terminal is not None:
        curves.append(CubicSegment(terminal[0], _add(terminal[0], _mul(target_direction, terminal_handle)),
                                   _sub(terminal[1], _mul(target_direction, terminal_handle)), terminal[1]))
    if len(curves) > spec.max_curve_segments:
        raise ValueError("curve segment budget exceeded")
    work = _Work(spec.max_evaluations)
    # Fit the complete link before checking clearance. Discarding a marker
    # after fitting a directed arrow would leave a head-length gap.
    shaft = tuple(curves)
    if spec.directed:
        shaft = _match_split_join(_trim_tail(shaft, values["head_length"], work))
    commands = 1 + len(shaft) + (5 if spec.directed else 0)
    if not shaft or commands > spec.max_commands:
        raise ValueError("curve arrow command budget exceeded")
    terminal_tangent = _unit(_sub(shaft[-1].p3, shaft[-1].p2), "trimmed shaft terminal tangent")
    terminal_angle = math.acos(max(-1.0, min(1.0,
        terminal_tangent[0] * target_direction[0] + terminal_tangent[1] * target_direction[1])))
    if terminal_angle > angle_limit + 1e-10:
        raise ValueError("trimmed shaft terminal tangent misses the declared target direction")
    head_base = shaft[-1].p3
    head_polygon = ()
    if spec.directed:
        arrow_vector = _sub(tip, head_base)
        arrow_length = hypot(*arrow_vector)
        if arrow_length <= 1e-8:
            raise ValueError("arrowhead trim leaves no target-directed head")
        alignment = (arrow_vector[0] * target_direction[0] +
                     arrow_vector[1] * target_direction[1]) / arrow_length
        if alignment <= 0 or math.acos(max(-1.0, min(1.0, alignment))) > angle_limit:
            raise ValueError("smoothed shaft endpoint cannot meet the declared target direction")
        if alignment * arrow_length < values["head_length"] * 0.5:
            raise ValueError("curved arrowhead has insufficient target-directed length")
        head_base, head_polygon = _arrowhead(tip, target_direction, values["head_length"],
                                             values["head_width"], base_center=head_base)

    samples = []
    curve_error = 0.0
    for curve in shaft:
        curve_error = max(curve_error, _flatten(curve, values["curve_tolerance"], spec.max_depth,
                                                work, spec.max_samples, samples))
    if len(samples) < 2 or _distance(samples[-1], head_base) > max(0.03, values["curve_tolerance"] * 2):
        raise ValueError("curve subdivision lost the arrowhead join")
    native_bound = 0.002
    centerline = LineString(samples)
    if not centerline.is_simple:
        raise ValueError("smoothed shaft self-intersects")
    head_shape = Polygon(head_polygon) if spec.directed else None
    shaft_radius = values["width"] / 2
    obstacle_clearances = []
    for source_id, _, geometry in obstacles:
        outline_clearance = centerline.distance(geometry) - shaft_radius - curve_error - native_bound
        obstacle_clearances.append((source_id, outline_clearance))
        if outline_clearance + 1e-8 < values["clearance"]:
            raise ValueError(f"smoothed shaft stroke violates clearance to obstacle {source_id}")
        if head_shape is None or source_id == spec.target_port.obstacle_id:
            continue
        arrow_clearance = head_shape.distance(geometry) - native_bound
        if head_shape.intersects(geometry) or arrow_clearance + 1e-8 < values["clearance"]:
            raise ValueError(f"arrowhead footprint collides with obstacle {source_id}")

    route_clearances = []
    try:
        forbidden_routes = tuple(islice(iter(spec.forbidden_routes), 501))
    except TypeError as error:
        raise ValueError("forbidden routes must be iterable") from error
    if len(forbidden_routes) > 500:
        raise ValueError("forbidden route count exceeds 500")
    seen_routes = set()
    for row in forbidden_routes:
        if not isinstance(row, (tuple, list)) or len(row) != 3:
            raise ValueError("forbidden route rows require (route_id, points, width)")
        route_id, route_points, route_width = row
        if not isinstance(route_id, str) or not route_id:
            raise ValueError("forbidden routes require stable IDs")
        if route_id in seen_routes or route_id == spec.route.route_id:
            raise ValueError("forbidden route IDs must be unique and differ from the current route")
        seen_routes.add(route_id)
        if not isinstance(route_points, (tuple, list)) or len(route_points) > 256:
            raise ValueError("forbidden route point count exceeds 256")
        other_points = tuple(_point(point, "forbidden route point") for point in route_points)
        if len(other_points) < 2:
            raise ValueError("forbidden routes need at least two points")
        other_width = _number(route_width, "forbidden route width", minimum=0, strict=True)
        other = LineString(other_points)
        separation = centerline.distance(other) - shaft_radius - other_width / 2 - curve_error - native_bound
        if head_shape is not None:
            separation = min(separation, head_shape.distance(other.buffer(other_width / 2)) - native_bound)
        route_clearances.append((route_id, separation))
        if separation + 1e-8 < values["clearance"]:
            raise ValueError(f"smoothed arrow footprint collides with route {route_id}")

    return PreparedCurveArrow(
        spec=spec,
        route_id=spec.route.route_id, source_id=spec.route.source_id, target_id=spec.route.target_id,
        shaft=shaft, centerline_samples=tuple(samples), head_tip=tip, head_base=head_base,
        head_polygon=head_polygon, width=values["width"], clearance=values["clearance"],
        curve_error_bound=curve_error, native_quantization_bound=native_bound,
        obstacle_clearances=tuple(obstacle_clearances), route_clearances=tuple(route_clearances),
        costs=(("native_shapes", 2 if spec.directed else 1), ("path_commands", commands),
               ("curve_segments", len(shaft)), ("dense_samples", len(samples)),
               ("evaluations", work.count)), ink=spec.ink.removeprefix("#").upper())


def emit_curve_arrow(canvas, prepared: PreparedCurveArrow, *, name: str):
    """Emit a native shaft and, only for directed edges, its head; restore the original slide tree on error."""
    from pptx_primitives import Canvas
    if not isinstance(canvas, Canvas) or not isinstance(prepared, PreparedCurveArrow):
        raise ValueError("emit_curve_arrow requires Canvas and PreparedCurveArrow")
    if not isinstance(prepared.spec, CurveArrowSpec):
        raise ValueError("prepared curve arrow must retain its source specification")
    expected = prepare_curve_arrow(prepared.spec)
    if expected != prepared:
        raise ValueError("prepared curve arrow does not match deterministic source preparation")
    if (not isinstance(prepared.shaft, tuple) or not prepared.shaft or
            len(prepared.shaft) > 512 or any(not isinstance(segment, CubicSegment) for segment in prepared.shaft)):
        raise ValueError("prepared arrow shaft has invalid bounded cubic geometry")
    _number(prepared.width, "prepared shaft width", minimum=0, strict=True)
    if not isinstance(prepared.ink, str) or len(prepared.ink) != 6:
        raise ValueError("prepared arrow ink must be six-digit RGB")
    try:
        int(prepared.ink, 16)
    except ValueError as error:
        raise ValueError("prepared arrow ink must be six-digit RGB") from error
    if (not isinstance(prepared.head_polygon, tuple) or len(prepared.head_polygon) != (3 if prepared.spec.directed else 0) or
            any(len(_point(point, "prepared arrowhead point")) != 2 for point in prepared.head_polygon)):
        raise ValueError("prepared arrowhead must be a three-point footprint")
    if not isinstance(name, str) or not name.strip():
        raise ValueError("arrow name must be nonempty")
    if not name.isascii() or any(char in name for char in ("/", "\\")):
        raise ValueError("arrow name must be a stable ASCII leaf name")
    commands = [("M", *prepared.shaft[0].p0)]
    commands.extend(("C", *segment.p1, *segment.p2, *segment.p3) for segment in prepared.shaft)
    tree = canvas.slide.shapes._spTree
    before = tuple(tree)
    try:
        shaft_shape = canvas.path(f"{name} / shaft", commands, None, prepared.ink, prepared.width)
        if not prepared.spec.directed:
            return (shaft_shape,)
        tip, left, right = prepared.head_polygon
        head_commands = [("M", *tip), ("L", *left), ("L", *right), ("L", *tip), ("Z",)]
        head_shape = canvas.path(f"{name} / arrowhead", head_commands, prepared.ink, None, 0)
        return (shaft_shape, head_shape)
    except Exception:
        for element in tuple(tree):
            if element not in before:
                tree.remove(element)
        raise
