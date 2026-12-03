# SPDX-License-Identifier: MIT
"""Bounded geometry for absolute Canvas M/L/C/Q/Z paths (standard library only).

Transform controls into final page logical px BEFORE calling these functions.
Bounds are analytic curve bounds, without stroke. Flattening controls geometric
error in those same units; it says nothing about DrawingML/PPT quantization.
"""
from dataclasses import dataclass
from math import copysign, fsum, hypot, isfinite, sqrt, ulp
from numbers import Real

MAX_COMMANDS = 20_000
MAX_POINTS = 200_000
MAX_SUBDIVISIONS = 200_000
MAX_DEPTH = 52
_ARITY = {'M': 2, 'L': 2, 'C': 6, 'Q': 4, 'Z': 0}


class PathGeometryError(ValueError):
    """Malformed input or numerically unrepresentable geometry."""


class PathBudgetError(PathGeometryError):
    """A budget prevented a complete, tolerance-respecting result."""


class PathPrecisionError(PathGeometryError):
    """Floating-point resolution cannot certify the requested tolerance."""


@dataclass(frozen=True)
class FlattenedEdge:
    """Provenance for one output edge; t refers to the original command."""
    command_index: int
    t0: float
    t1: float
    error_bound: float


@dataclass(frozen=True)
class FlattenedSubpath:
    """Ordered vertices and edges; closed paths end at their first vertex.

    An already coincident end is not appended again by Z. Move-only subpaths
    remain one point. Edges align with consecutive vertex pairs.
    """
    points: tuple
    edges: tuple
    closed: bool


@dataclass(frozen=True)
class FlattenedPath:
    subpaths: tuple
    tolerance: float
    point_count: int
    subdivisions: int
    depth_reached: int
    max_error_bound: float

    def to_commands(self):
        """Return immutable Canvas M/L/Z commands with the same subpath state."""
        commands = []
        for subpath in self.subpaths:
            commands.append(('M', *subpath.points[0]))
            points = subpath.points[1:]
            if subpath.closed and len(subpath.points) > 1:
                points = points[:-1]  # Z supplies the final edge.
            commands.extend(('L', *point) for point in points)
            if subpath.closed:
                commands.append(('Z',))
        return tuple(commands)


def _integer(value, name, minimum, maximum):
    if isinstance(value, bool) or not isinstance(value, int) or not minimum <= value <= maximum:
        raise PathGeometryError(f'{name} must be an integer in [{minimum}, {maximum}]')
    return value


def _number(value):
    if isinstance(value, bool) or not isinstance(value, Real):
        raise PathGeometryError('path coordinates must be finite real numbers')
    try:
        value = float(value)
    except (TypeError, ValueError, OverflowError) as error:
        raise PathGeometryError('path coordinate is outside floating-point range') from error
    if not isfinite(value):
        raise PathGeometryError('path coordinates must be finite real numbers')
    return value


def _commands(commands, max_commands):
    _integer(max_commands, 'max_commands', 1, MAX_COMMANDS)
    try:
        iterator = iter(commands)
    except TypeError as error:
        raise PathGeometryError('commands must be an iterable of M/L/C/Q/Z rows') from error
    result = []
    for row in iterator:
        if len(result) >= max_commands:
            raise PathBudgetError('input command budget exceeded')
        # A fixed-size row prevents an unbounded nested iterator allocation.
        if not isinstance(row, (tuple, list)) or not row or not isinstance(row[0], str):
            raise PathGeometryError('each command must be a tuple/list with an uppercase opcode')
        op = row[0]
        if op not in _ARITY or len(row) != _ARITY[op] + 1:
            raise PathGeometryError('invalid absolute M/L/C/Q/Z command or arity')
        if not result and op != 'M':
            raise PathGeometryError('a nonempty path must begin with M')
        result.append((op, *(_number(value) for value in row[1:])))
    return tuple(result)


def _mix(a, b, t):
    return tuple((1 - t) * x + t * y for x, y in zip(a, b))


def _evaluate(controls, t):
    while len(controls) > 1:
        controls = tuple(_mix(a, b, t) for a, b in zip(controls, controls[1:]))
    point = controls[0]
    if not all(isfinite(value) for value in point):
        raise PathPrecisionError('curve evaluation exceeded floating-point range')
    return point


def _roots(values):
    """Interior roots of one component of a Q/C derivative, scaled first."""
    # Subtract first to retain small variations about a large translation.
    differences = tuple(b - a for a, b in zip(values, values[1:]))
    if not all(isfinite(value) for value in differences):
        scale = max(abs(value) for value in values)
        scaled = tuple(value / scale for value in values)
        differences = tuple(b - a for a, b in zip(scaled, scaled[1:]))
    scale = max(abs(value) for value in differences)
    if scale == 0:
        return ()
    d = tuple(value / scale for value in differences)
    if len(d) == 2:
        denominator = d[0] - d[1]
        roots = (d[0] / denominator,) if denominator else ()
    else:
        a, b, c = fsum((d[0], -2*d[1], d[2])), 2*(d[1] - d[0]), d[0]
        if a == 0:
            roots = (-c/b,) if b else ()
        else:
            discriminant = fsum((b*b, -4*a*c))
            if discriminant < 0:
                return ()
            q = -.5 * (b + copysign(sqrt(discriminant), b))
            roots = (q/a, c/q) if q else (-b/(2*a),)
    return tuple(root for root in roots if 0 < root < 1)


def path_bounds(commands, *, max_commands=MAX_COMMANDS):
    """Return (min_x, min_y, max_x, max_y), or None for an empty path.

    Uses endpoints and all interior real Q/C derivative roots, rather than a
    control hull or samples. Isolated M anchors are included; Z adds a line
    back to the current subpath start. No stroke width, effects or PPT rounding.
    Analytic extrema are evaluated in IEEE double precision.
    """
    rows = _commands(commands, max_commands)
    bounds = None
    current = start = None
    for op, *values in rows:
        points = tuple(zip(values[::2], values[1::2]))
        if op == 'M':
            current = start = points[0]
            candidates = (current,)
        elif op == 'Z':
            current = start
            candidates = (current,)
        else:
            controls = (current, *points)
            candidates = [current, points[-1]]
            if op in ('C', 'Q'):
                # Solve and evaluate in both parameter directions. A root
                # arbitrarily near t=1 can round to the excluded endpoint,
                # and a cubic's forward discriminant can cancel there. The
                # reversed curve retains its small u=1-t directly; converting
                # it back to t before evaluation would lose that information.
                for directed in (controls, controls[::-1]):
                    for axis in (0, 1):
                        candidates.extend(_evaluate(directed, t)
                                          for t in _roots(tuple(p[axis] for p in directed)))
            current = points[-1]
        for x, y in candidates:
            bounds = (x, y, x, y) if bounds is None else (
                min(bounds[0], x), min(bounds[1], y), max(bounds[2], x), max(bounds[3], y))
    return bounds


def _split(controls):
    left, right = [controls[0]], [controls[-1]]
    while len(controls) > 1:
        controls = tuple(_mix(a, b, .5) for a, b in zip(controls, controls[1:]))
        left.append(controls[0])
        right.append(controls[-1])
    return tuple(left), tuple(reversed(right))


def _flatness(controls):
    # The chord, degree elevated to the curve's degree, has controls L(i/n).
    # B(t)-L(t) is a Bezier curve of these control differences. Its convex
    # hull gives a uniform SAME-PARAMETER distance bound, including loops,
    # collinear reversals and coincident endpoints; no midpoint heuristic.
    degree = len(controls) - 1
    return max(hypot(*(p - q for p, q in zip(point, _mix(controls[0], controls[-1], i/degree))))
               for i, point in enumerate(controls[1:-1], 1))


def flatten_path(commands, *, tolerance, max_commands=MAX_COMMANDS,
                 max_points=MAX_POINTS, max_subdivisions=MAX_SUBDIVISIONS,
                 max_depth=32):
    """Adaptively replace Q/C curves by ordered lines, or raise without output.

    tolerance is a strictly positive geometric error in final page logical px.
    It bounds pointwise curve-to-chord distance on every retained t interval
    (hence symmetric Hausdorff distance), with a conservative float allowance.
    Apply all affine transforms to input coordinates first. PPT quantization,
    SVG arc-to-cubic error, stroke expansion and topology repair are separate.

    Budgets count input rows, stored vertices across ALL subpaths, binary
    splits across ALL curves, and depth per original curve (root depth = 0).
    Z closes its current run; a following draw starts a new open run at the
    closed start, matching SVG semantics without losing the closed contour.
    """
    tolerance = _number(tolerance)
    if tolerance <= 0:
        raise PathGeometryError('tolerance must be strictly positive')
    _integer(max_points, 'max_points', 1, MAX_POINTS)
    _integer(max_subdivisions, 'max_subdivisions', 0, MAX_SUBDIVISIONS)
    _integer(max_depth, 'max_depth', 0, MAX_DEPTH)
    rows = _commands(commands, max_commands)
    subpaths, points, edges = [], [], []
    current = start = None
    point_count = subdivisions = depth_reached = 0
    max_error_bound = 0.0

    def append(point, edge=None):
        nonlocal point_count, max_error_bound
        if point_count >= max_points:
            raise PathBudgetError('output point budget exceeded')
        points.append(point)
        point_count += 1
        if edge is not None:
            edges.append(edge)
            max_error_bound = max(max_error_bound, edge.error_bound)

    def finish(closed):
        if points:
            subpaths.append(FlattenedSubpath(tuple(points), tuple(edges), closed))
            points.clear()
            edges.clear()

    for index, row in enumerate(rows):
        op = row[0]
        vertices = tuple(zip(row[1::2], row[2::2]))
        if op == 'M':
            finish(False)
            current = start = vertices[0]
            append(current)
            continue
        if not points:
            append(current)  # continuation or repeated Z after a closed run
        if op == 'Z':
            if current != start:
                append(start, FlattenedEdge(index, 0.0, 1.0, 0.0))
            current = start
            finish(True)
        elif op == 'L':
            current = vertices[-1]
            append(current, FlattenedEdge(index, 0.0, 1.0, 0.0))
        else:
            controls = (current, *vertices)
            scale = max(abs(value) for point in controls for value in point)
            # At most 3 midpoint levels per split, each a half-sum per axis.
            # 64 ulps per depth also covers chord interpolation, subtraction,
            # hypot, and accumulated subdivision rounding. Reject precision
            # limits instead of accepting a stagnated midpoint as "flat".
            unit_roundoff = 64 * ulp(scale)
            pending = [(controls, 0.0, 1.0, 0)]
            while pending:
                segment, t0, t1, depth = pending.pop()
                depth_reached = max(depth_reached, depth)
                allowance = unit_roundoff * (depth + 1)
                if not isfinite(allowance) or allowance >= tolerance:
                    raise PathPrecisionError('tolerance is below floating-point resolution at this coordinate scale')
                bound = _flatness(segment) + allowance
                if not isfinite(bound):
                    raise PathPrecisionError('flatness evaluation exceeded floating-point range')
                if bound <= tolerance:
                    append(segment[-1], FlattenedEdge(index, t0, t1, bound))
                    continue
                if depth >= max_depth:
                    raise PathBudgetError('curve depth budget exhausted before meeting tolerance')
                if subdivisions >= max_subdivisions:
                    raise PathBudgetError('curve subdivision budget exhausted before meeting tolerance')
                left, right = _split(segment)
                middle = (t0 + t1) / 2
                subdivisions += 1
                pending.extend(((right, middle, t1, depth + 1), (left, t0, middle, depth + 1)))
            current = vertices[-1]
    finish(False)
    return FlattenedPath(tuple(subpaths), tolerance, point_count, subdivisions,
                         depth_reached, max_error_bound)
