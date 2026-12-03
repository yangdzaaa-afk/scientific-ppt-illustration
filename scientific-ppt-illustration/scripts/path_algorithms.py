# SPDX-License-Identifier: MIT
"""Bounded operations on open 2-D polylines; no general curve/boolean solver.

Variable-width output is one closed flat ribbon, never a circular pipe. Curved
input should first be sampled at a resolution appropriate to publication size.
"""
from math import hypot
from numbers import Real

from drawingml import finite_numbers


def _points(points):
    try:
        result = tuple(tuple(point) for point in points)
    except TypeError as error:
        raise ValueError('points must be coordinate pairs') from error
    if len(result) < 2 or any(len(point) != 2 for point in result):
        raise ValueError('an open polyline requires at least two coordinate pairs')
    for point in result:
        finite_numbers(point, 'polyline coordinate')
    if any(hypot(b[0]-a[0], b[1]-a[1]) <= 1e-12 for a, b in zip(result, result[1:])):
        raise ValueError('consecutive polyline points must differ')
    if hypot(result[-1][0]-result[0][0],result[-1][1]-result[0][1]) <= 1e-12:
        raise ValueError('closed polylines are not supported by these open-path helpers')
    return result


def _lengths(points):
    values = [0.0]
    for a, b in zip(points, points[1:]):
        values.append(values[-1]+hypot(b[0]-a[0], b[1]-a[1]))
    return values


def _budget(value):
    if isinstance(value,bool) or not isinstance(value,int) or value < 2:
        raise ValueError('max_points must be an integer of at least two')
    return value


def _interpolate(values, distances, position):
    index = 0
    while index < len(distances)-2 and distances[index+1] < position:
        index += 1
    fraction = (position-distances[index])/(distances[index+1]-distances[index])
    return values[index]*(1-fraction)+values[index+1]*fraction


def resample_polyline(points, *, count=40, max_points=1000):
    """Resample at equal accumulated arc-length; preserve both endpoints."""
    points = _points(points)
    max_points = _budget(max_points)
    if isinstance(count, bool) or not isinstance(count, int) or not 2 <= count <= max_points:
        raise ValueError('count must be an integer in [2, max_points]')
    distances = _lengths(points)
    xs, ys = tuple(point[0] for point in points), tuple(point[1] for point in points)
    return tuple((_interpolate(xs, distances, distances[-1]*index/(count-1)),
                  _interpolate(ys, distances, distances[-1]*index/(count-1))) for index in range(count))


def _point_segment_distance(point, a, b):
    dx, dy = b[0]-a[0], b[1]-a[1]
    length = dx*dx+dy*dy
    fraction = max(0, min(1, ((point[0]-a[0])*dx+(point[1]-a[1])*dy)/length)) if length else 0
    return hypot(point[0]-a[0]-fraction*dx, point[1]-a[1]-fraction*dy)


def simplify_polyline(points, *, tolerance=.5):
    """Ramer-Douglas-Peucker simplification with a model-unit tolerance."""
    points = _points(points)
    finite_numbers((tolerance,), 'tolerance')
    if tolerance < 0:
        raise ValueError('tolerance must be nonnegative')
    keep = {0, len(points)-1}; pending = [(0, len(points)-1)]
    while pending:
        first, last = pending.pop()
        if last-first <= 1:
            continue
        distance, index = max((_point_segment_distance(points[index], points[first], points[last]), index)
                              for index in range(first+1, last))
        if distance > tolerance:
            keep.add(index); pending.extend(((first, index), (index, last)))
    return tuple(points[index] for index in sorted(keep))


def _proper_intersection(a, b, c, d):
    def cross(p, q, r):
        return (q[0]-p[0])*(r[1]-p[1])-(q[1]-p[1])*(r[0]-p[0])
    return cross(a,b,c)*cross(a,b,d) < -1e-12 and cross(c,d,a)*cross(c,d,b) < -1e-12


def variable_width_outline(points, widths, *, samples=None, max_points=1000, miter_limit=4):
    """Convert an open centerline into an editable closed M/L/Z ribbon.

    widths is one nonnegative full width, one width per input point, or a
    callable receiving normalized arc position in [0,1]. Zero at either end
    makes a tapered tip; interior widths must stay positive. Sharp turns use
    bevel joins when a miter would exceed miter_limit. Obvious crossings are
    rejected; this is not a general self-intersection repair algorithm.
    """
    original = _points(points)
    max_points = _budget(max_points)
    if len(original) > max_points:
        raise ValueError('input exceeds point budget')
    finite_numbers((miter_limit,), 'miter_limit')
    if miter_limit < 1:
        raise ValueError('miter_limit must be at least one')
    original_distances = _lengths(original)
    if callable(widths):
        width_at = widths
    elif isinstance(widths, Real):
        finite_numbers((widths,), 'width')
        width_at = lambda position: widths
    else:
        try:
            values = tuple(widths)
        except TypeError as error:
            raise ValueError('widths must be scalar, callable or one width per vertex') from error
        if len(values) != len(original):
            raise ValueError('width count must match input centerline vertices')
        finite_numbers(values, 'width')
        if any(value < 0 for value in values):
            raise ValueError('widths must be nonnegative')
        width_at = lambda position: _interpolate(values, original_distances, position*original_distances[-1])
    points = resample_polyline(original, count=samples, max_points=max_points) if samples is not None else original
    distances = _lengths(points)
    widths = tuple(width_at(distance/distances[-1]) for distance in distances)
    finite_numbers(widths, 'width')
    if any(width < 0 for width in widths) or any(width <= 0 for width in widths[1:-1]) or not any(width > 0 for width in widths):
        raise ValueError('interior widths must be positive; end widths may be zero')
    normals = []
    for a, b in zip(points, points[1:]):
        length = hypot(b[0]-a[0], b[1]-a[1])
        normals.append((-(b[1]-a[1])/length, (b[0]-a[0])/length))
    sides = [[], []]
    for index, (point, width) in enumerate(zip(points, widths)):
        half = width/2
        before, after = normals[max(0,index-1)], normals[min(index,len(normals)-1)]
        mx, my = before[0]+after[0], before[1]+after[1]
        length = hypot(mx, my)
        if length <= 1e-12:
            raise ValueError('a centerline cannot reverse direction by 180 degrees')
        mx, my = mx/length, my/length
        denominator = mx*before[0]+my*before[1]
        vectors = [(mx*half/denominator,my*half/denominator)]
        if abs(1/denominator) > miter_limit:
            vectors = [(before[0]*half,before[1]*half),(after[0]*half,after[1]*half)]
        for side, sign in zip(sides,(1,-1)):
            side.extend((point[0]+sign*x,point[1]+sign*y) for x,y in vectors)
    outline = sides[0]+list(reversed(sides[1]))
    compact = []
    for point in outline:
        if not compact or hypot(point[0]-compact[-1][0],point[1]-compact[-1][1]) > 1e-12:
            compact.append(point)
    if len(compact)>1 and hypot(compact[-1][0]-compact[0][0],compact[-1][1]-compact[0][1]) <= 1e-12:
        compact.pop()
    if len(compact) > 4*max_points:
        raise ValueError('outline exceeds point budget')
    for first in range(len(compact)):
        for second in range(first+2,len(compact)):
            if first == 0 and second == len(compact)-1:
                continue
            if _proper_intersection(compact[first], compact[(first+1)%len(compact)],
                                    compact[second], compact[(second+1)%len(compact)]):
                raise ValueError('ribbon self-intersects; reduce width or simplify the centerline')
    return [('M',*compact[0]), *[('L',*point) for point in compact[1:]], ('Z',)]
